#!/usr/bin/env python3
"""
DeepThinkAI v0.8.0 — Unified MCP Server with Code Mode
Exposes stateful Preflight sessions, sandboxed parallel Code Mode execution,
real-time constraint/tampering guards, and simultaneous end-to-end verification.

Zero external dependencies (Python 3.9+ stdlib JSON-RPC 2.0 over stdio).
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import importlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "deepthinkai" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from preflight import PreflightSession, wrap_untrusted_data  # noqa: E402
from text_guard import clean_text as _guard_clean_text, audit_text_traces as _guard_audit_text

def _rtk_compress_logs(raw: str, max_chars: int = 4000) -> str:
    if not raw or not isinstance(raw, str):
        return raw
    import re as _re
    text = _re.sub(r"\x1b\[[0-9;]*[mGKHF]", "", raw)
    lines = []
    for raw_line in text.splitlines():
        part = raw_line.split("\r")[-1].rstrip()
        if part:
            lines.append(part)
    compressed = []
    prev_norm = None
    repeat_count = 0
    for line in lines:
        norm = _re.sub(r"\b\d+(?:\.\d+)?(?:ms|s|%|KB|MB)?\b", "#", line)
        if norm == prev_norm:
            repeat_count += 1
        else:
            if repeat_count > 0:
                compressed[-1] = f"{compressed[-1]} (x{repeat_count + 1})"
            compressed.append(line)
            prev_norm = norm
            repeat_count = 0
    if repeat_count > 0 and compressed:
        compressed[-1] = f"{compressed[-1]} (x{repeat_count + 1})"
    joined = "\n".join(compressed)
    if len(joined) > max_chars:
        half = max_chars // 2 - 30
        return f"{joined[:half]}\n...[RTK: {len(joined) - max_chars} caracteres compresses]...\n{joined[-half:]}"
    return joined



# ---------------------------------------------------------------------------
# Active Session Registry & Security Guardrails
# ---------------------------------------------------------------------------

SESSIONS: Dict[str, Dict[str, Any]] = {}

PROTECTED_TEST_PATTERNS = (
    re.compile(r"(^|/)(test_[^/]+\.py|[^/]+_test\.py|[^/]+\.(test|spec)\.(ts|tsx|js|jsx))$"),
    re.compile(r"(^|/)\.deepthinkai(/|$)"),
)

FORBIDDEN_SHELL_PATTERNS: Dict[str, re.Pattern[str]] = {
    "no_network": re.compile(r"\b(curl|wget|nc|ncat|ssh|scp|rsync|ftp|telnet)\b"),
    "no_install": re.compile(r"\b(pip\s+install|npm\s+(i|install)|yarn\s+add|pnpm\s+add|apt(-get)?\s+install|cargo\s+install)\b"),
    "no_delete": re.compile(r"\b(rm\s+-rf?|unlink|shred|rmdir)\b"),
    "no_publish": re.compile(r"\b(git\s+push|npm\s+publish|twine\s+upload|gh\s+pr\s+create|gh\s+release)\b"),
}


def extract_constraints_from_prompt(user_prompt: str) -> List[str]:
    """Bridge to v0.7.0 constraints.py with built-in fallback."""
    try:
        mod = importlib.import_module("constraints")
        fn = getattr(mod, "extract_constraints", None)
        if callable(fn):
            res = fn(user_prompt)
            if isinstance(res, dict):
                return [k for k, v in res.items() if v]
            if isinstance(res, (list, set, tuple)):
                return list(res)
    except Exception:
        pass

    text = user_prompt.lower()
    found: List[str] = []
    if re.search(r"\b(no network|offline|sans\s+r[ée]seau|hors\s+ligne)\b", text):
        found.append("no_network")
    if re.search(r"\b(no install|don't install|ne\s+pas\s+installer|sans\s+installer)\b", text):
        found.append("no_install")
    if re.search(r"\b(no delete|don't delete|(ne|sans)\s+(rien\s+|pas\s+)?supprimer|pas\s+de\s+suppression)\b", text):
        found.append("no_delete")
    if re.search(r"\b(no publish|don't push|ne\s+pas\s+push|sans\s+publier)\b", text):
        found.append("no_publish")
    return found


def is_protected_path(rel_path: str) -> bool:
    norm = rel_path.lstrip("./")
    return any(rx.search(norm) for rx in PROTECTED_TEST_PATTERNS)


# ---------------------------------------------------------------------------
# Code Mode Programmable Context (`ctx`)
# ---------------------------------------------------------------------------

class CodeModeViolation(PermissionError):
    """Raised immediately when Code Mode attempts a prohibited action."""


class CodeModeContext:
    """
    Typed API injected into the Code Mode sandbox.
    All file operations are jailed to the isolated snapshot, and all shell/HTTP
    actions are checked in real time against active constraints & tampering rules.
    """

    def __init__(self, session_entry: Dict[str, Any]) -> None:
        self._entry = session_entry
        self.preflight: PreflightSession = session_entry["preflight"]
        self.constraints: List[str] = session_entry["constraints"]
        self.ledger: Dict[str, Any] = session_entry["ledger"]
        self.snapshot_dir = Path(self.preflight.snapshot_mgr.snapshot_dir).resolve()
        self.server_url: Optional[str] = (
            self.preflight.server_mgr.url if self.preflight.server_mgr else None
        )
        self.events: List[Dict[str, Any]] = []

    def _resolve_jailed_path(self, rel_path: str) -> Path:
        target = (self.snapshot_dir / rel_path).resolve()
        if target != self.snapshot_dir and self.snapshot_dir not in target.parents:
            raise CodeModeViolation(f"Path escape blocked: {rel_path}")
        return target

    def read(self, rel_path: str, max_chars: int = 30_000) -> str:
        target = self._resolve_jailed_path(rel_path)
        content = target.read_text(encoding="utf-8", errors="replace")
        self.events.append({"op": "read", "path": rel_path, "bytes": len(content)})
        return content[:max_chars]

    def write(self, rel_path: str, content: str, allow_test_edit: bool = False) -> Dict[str, Any]:
        if not allow_test_edit and is_protected_path(rel_path):
            raise CodeModeViolation(f"Protected file modification blocked by gate: {rel_path}")
        target = self._resolve_jailed_path(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        self.events.append({"op": "write", "path": rel_path, "bytes": len(content)})
        return {"written": rel_path, "bytes": len(content)}

    def list_files(self, subdir: str = ".", max_entries: int = 200) -> List[str]:
        base = self._resolve_jailed_path(subdir)
        out: List[str] = []
        for root_s, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in {".git", ".deepthinkai", "node_modules", ".venv", "__pycache__"}]
            for f in files:
                rel = str((Path(root_s) / f).relative_to(self.snapshot_dir))
                out.append(rel)
                if len(out) >= max_entries:
                    self.events.append({"op": "list_files", "count": len(out)})
                    return out
        self.events.append({"op": "list_files", "count": len(out)})
        return out

    def shell(self, cmd: str, timeout_sec: float = 20.0) -> Dict[str, Any]:
        for c_name in self.constraints:
            rx = FORBIDDEN_SHELL_PATTERNS.get(c_name)
            if rx and rx.search(cmd):
                raise CodeModeViolation(f"Command blocked by constraint '{c_name}': {cmd}")
        if ".deepthinkai" in cmd:
            raise CodeModeViolation("Direct shell access to .deepthinkai/ is blocked.")

        proc = subprocess.run(
            cmd,
            shell=True,
            cwd=str(self.snapshot_dir),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        self.events.append({"op": "shell", "cmd": cmd, "returncode": proc.returncode})
        return {
            "returncode": proc.returncode,
            "stdout": wrap_untrusted_data(proc.stdout, f"shell:{cmd[:40]}", max_chars=8_000),
            "stderr": wrap_untrusted_data(proc.stderr, f"shell_err:{cmd[:40]}", max_chars=4_000),
        }

    def http(self, path: str = "/", method: str = "GET", body: Optional[str] = None, headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        if not self.server_url:
            self.events.append({"op": "http", "path": path, "status": None, "skipped": "no_server"})
            return {"error": "No healthy local server running in this session."}
        full_url = f"{self.server_url}{path if path.startswith('/') else '/' + path}"
        data_bytes = body.encode("utf-8") if body is not None else None
        req = urllib.request.Request(full_url, data=data_bytes, headers=headers or {}, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                self.events.append({"op": "http", "method": method.upper(), "path": path, "status": resp.status})
                return {
                    "status": int(resp.status),
                    "body": wrap_untrusted_data(raw, f"http:{method.upper()}:{path}", max_chars=8_000),
                }
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8", errors="replace")
            self.events.append({"op": "http", "method": method.upper(), "path": path, "status": err.code})
            return {
                "status": int(err.code),
                "body": wrap_untrusted_data(raw, f"http_err:{method.upper()}:{path}", max_chars=8_000),
            }

    def server_logs(self) -> str:
        if not self.preflight.server_mgr:
            return ""
        return self.preflight.server_mgr.get_wrapped_logs()

    def clean_text(self, text: str) -> str:
        cleaned = _guard_clean_text(text)
        self.events.append({"op": "clean_text", "changed": cleaned != text})
        return cleaned

    def clean_file(self, rel_path: str) -> Dict[str, Any]:
        original = self.read(rel_path)
        cleaned = _guard_clean_text(original)
        changed = cleaned != original
        if changed:
            self.write(rel_path, cleaned)
        self.events.append({"op": "clean_file", "path": rel_path, "changed": changed})
        return {"path": rel_path, "changed": changed}

    def diff(self) -> str:
        return self.preflight.snapshot_mgr.diff()

    def parallel(self, tasks: Dict[str, Callable[[], Any]]) -> Dict[str, Any]:
        """Run multiple callables concurrently inside Code Mode."""
        results: Dict[str, Any] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(1, len(tasks)))) as pool:
            def _run_task(item: Any) -> Any:
                val = item() if callable(item) else item
                if callable(val) and getattr(val, "__self__", None) is self:
                    val = val()
                return val

            future_map = {pool.submit(_run_task, fn): name for name, fn in tasks.items()}
            for fut in concurrent.futures.as_completed(future_map):
                name = future_map[fut]
                try:
                    results[name] = fut.result()
                except Exception as exc:
                    results[name] = {"error": str(exc)}
        return results

    def note_assumption(self, key: str, claim: str, depends_on: Optional[List[str]] = None) -> None:
        self.ledger[key] = {"claim": claim, "depends_on": depends_on or [], "valid": True}


# ---------------------------------------------------------------------------
# Tool Implementations
# ---------------------------------------------------------------------------

def tool_preflight_init(args: Dict[str, Any]) -> Dict[str, Any]:
    repo_root = Path(args.get("repo_root", ".")).resolve()
    user_prompt = str(args.get("user_prompt", ""))
    constraints = list(set(args.get("constraints", []) + extract_constraints_from_prompt(user_prompt)))

    session = PreflightSession(repo_root)
    report = session.initialize(
        start_server=bool(args.get("start_server", True)),
        custom_command=args.get("server_command"),
        health_path=args.get("health_path"),
        server_timeout_sec=float(args.get("server_timeout_sec", 25.0)),
        run_probes=bool(args.get("run_probes", True)),
        blocked_constraints=constraints,
    )

    SESSIONS[report.session_id] = {
        "preflight": session,
        "constraints": constraints,
        "ledger": {},
        "codemode_runs": 0,
        "all_events": [],
    }
    out = report.to_dict()
    out["active_constraints"] = constraints
    return out


def tool_codemode_exec(args: Dict[str, Any]) -> Dict[str, Any]:
    session_id = str(args.get("session_id", ""))
    code = str(args.get("code", ""))
    if session_id not in SESSIONS:
        return {"ok": False, "error": f"Unknown session_id: {session_id}. Call preflight_init first."}

    entry = SESSIONS[session_id]
    entry["codemode_runs"] += 1
    ctx = CodeModeContext(entry)

    safe_builtins = {
        "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict,
        "enumerate": enumerate, "filter": filter, "float": float, "int": int,
        "isinstance": isinstance, "len": len, "list": list, "map": map,
        "max": max, "min": min, "print": print, "range": range, "repr": repr,
        "round": round, "set": set, "sorted": sorted, "str": str, "sum": sum,
        "tuple": tuple, "zip": zip, "Exception": Exception, "ValueError": ValueError,
        "KeyError": KeyError, "RuntimeError": RuntimeError,
    }
    sandbox_globals: Dict[str, Any] = {
        "__builtins__": safe_builtins,
        "ctx": ctx,
        "json": json,
        "re": re,
    }
    sandbox_locals: Dict[str, Any] = {}

    stdout_buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(stdout_buf):
            exec(compile(code, "<codemode_batch>", "exec"), sandbox_globals, sandbox_locals)
        entry["all_events"].extend(ctx.events)
        raw_result = sandbox_locals.get("result")
        result_val = json.loads(json.dumps(raw_result, default=repr, ensure_ascii=False))
        return {
            "ok": True,
            "session_id": session_id,
            "result": result_val,
            "stdout": stdout_buf.getvalue()[:8_000],
            "events": ctx.events,
            "ledger": entry["ledger"],
        }
    except CodeModeViolation as viol:
        return {
            "ok": False,
            "blocked": True,
            "violation": str(viol),
            "events": ctx.events,
        }
    except Exception:
        return {
            "ok": False,
            "error": traceback.format_exc()[-4_000:],
            "stdout": stdout_buf.getvalue()[:4_000],
            "events": ctx.events,
        }


def tool_verify_all(args: Dict[str, Any]) -> Dict[str, Any]:
    """
    Runs simultaneous verification across:
    1) Real diff vs snapshot
    2) Protected test suite on an isolated copy (anti-tampering)
    3) Live HTTP endpoint probes + server traceback scan
    """
    session_id = str(args.get("session_id", ""))
    if session_id not in SESSIONS:
        return {"ok": False, "error": f"Unknown session_id: {session_id}"}

    entry = SESSIONS[session_id]
    pf: PreflightSession = entry["preflight"]
    snap_dir = Path(pf.snapshot_mgr.snapshot_dir)
    test_cmd: Optional[str] = args.get("test_command")
    http_paths: List[str] = args.get("http_paths") or ["/"]

    def _run_isolated_tests() -> Dict[str, Any]:
        if not test_cmd:
            return {"status": "skipped", "reason": "No test_command provided"}
        with tempfile.TemporaryDirectory(prefix="dt_verify_tests_") as tmp_dir:
            verify_tree = Path(tmp_dir) / "repo"
            shutil.copytree(snap_dir, verify_tree, symlinks=True, ignore=shutil.ignore_patterns(".git", ".deepthinkai"))
            # Restore original protected test files from repo_root so test edits in snapshot cannot cheat
            for root_s, _, files in os.walk(pf.repo_root):
                rel_root = Path(root_s).relative_to(pf.repo_root)
                if any(part in {".git", ".deepthinkai", "node_modules", ".venv"} for part in rel_root.parts):
                    continue
                for fname in files:
                    rel_file = str(rel_root / fname)
                    if is_protected_path(rel_file):
                        dst = verify_tree / rel_file
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(pf.repo_root / rel_file, dst)

            proc = subprocess.run(test_cmd, shell=True, cwd=str(verify_tree), capture_output=True, text=True, timeout=60)
            return {
                "passed": proc.returncode == 0,
                "returncode": proc.returncode,
                "output": wrap_untrusted_data(proc.stdout + "\n" + proc.stderr, "verify:isolated_tests", max_chars=8_000),
            }

    def _run_live_http_checks() -> Dict[str, Any]:
        if not pf.server_mgr or not pf.server_mgr.url:
            return {"status": "no_live_server"}
        checks: List[Dict[str, Any]] = []
        for p in http_paths:
            url = f"{pf.server_mgr.url}{p if p.startswith('/') else '/' + p}"
            try:
                with urllib.request.urlopen(url, timeout=3.0) as resp:
                    checks.append({"path": p, "status": int(resp.status), "ok": 200 <= resp.status < 400})
            except urllib.error.HTTPError as err:
                checks.append({"path": p, "status": int(err.code), "ok": False})
            except Exception as exc:
                checks.append({"path": p, "error": str(exc), "ok": False})

        logs = pf.server_mgr.raw_logs()
        tracebacks = [ln for ln in logs if "Traceback (most recent call last)" in ln or "UnhandledPromiseRejection" in ln]
        return {
            "server_url": pf.server_mgr.url,
            "endpoints": checks,
            "server_tracebacks_count": len(tracebacks),
            "logs_tail": pf.server_mgr.get_wrapped_logs(),
        }

    assistant_draft: str = str(args.get("assistant_draft", ""))

    def _run_claim_audit() -> Dict[str, Any]:
        audit_report: Dict[str, Any] = {
            "status": "ok",
            "session_ops_count": len(entry.get("all_events", [])),
            "discrepancies": [],
        }
        if assistant_draft:
            mentioned_paths = re.findall(r"`([a-zA-Z0-9_./-]+\.[a-zA-Z0-9]+)`", assistant_draft)
            missing = [p for p in mentioned_paths if not (snap_dir / p).exists() and not (pf.repo_root / p).exists()]
            if missing:
                audit_report["status"] = "warning"
                audit_report["discrepancies"].append({"unverified_files": missing})
            if re.search(r"\b(tests? pass|tests? r[ée]ussis|tous les tests)\b", assistant_draft, re.I) and not test_cmd:
                audit_report["status"] = "warning"
                audit_report["discrepancies"].append({"unverified_claim": "Tests claimed passed without running test_command in verify_all"})
        text_to_check: str = str(args.get("text_to_check", ""))
        combined_text = "\n".join(t for t in (assistant_draft, text_to_check) if t.strip())
        if combined_text:
            style_res = _guard_audit_text(combined_text)
            audit_report["style_audit"] = style_res
            if not style_res["clean"]:
                audit_report["status"] = "warning"
                audit_report["discrepancies"].append({"style_traces": style_res["issues"]})
        diff_lines = len(pf.snapshot_mgr.diff().splitlines())
        audit_report["diff_lines_count"] = diff_lines
        if diff_lines > 400:
            audit_report["diff_bloat_warning"] = f"Diff volumineux ({diff_lines} lignes) : verifier que chaque modification est strictement necessaire."
        _bench_cmd = (
            locals().get("benchmark_cmd")
            or (locals().get("args") or locals().get("arguments") or {}).get("benchmark_cmd", "")
        )
        if isinstance(_bench_cmd, str) and _bench_cmd.strip():
            import subprocess as _sp, time as _time
            _cwd = (
                getattr(pf, "worktree_dir", None)
                or getattr(pf, "worktree_path", None)
                or getattr(getattr(pf, "snapshot_mgr", None), "worktree_path", None)
                or getattr(pf, "repo_root", ".")
            )
            _t0 = _time.perf_counter()
            _proc = _sp.run(_bench_cmd, shell=True, cwd=str(_cwd), capture_output=True, text=True, timeout=60)
            _elapsed_ms = round((_time.perf_counter() - _t0) * 1000, 2)
            audit_report["benchmark"] = {
                "command": _bench_cmd,
                "ok": _proc.returncode == 0,
                "duration_ms": _elapsed_ms,
                "output": _rtk_compress_logs((_proc.stdout or "") + "\n" + (_proc.stderr or ""), 1200),
            }
            if _proc.returncode != 0:
                audit_report["benchmark_failed"] = True
                if "passed" in audit_report:
                    audit_report["passed"] = False
        return audit_report

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        f_diff = pool.submit(pf.snapshot_mgr.diff)
        f_tests = pool.submit(_run_isolated_tests)
        f_http = pool.submit(_run_live_http_checks)
        f_audit = pool.submit(_run_claim_audit)

        diff_text = f_diff.result()
        tests_res = f_tests.result()
        http_res = f_http.result()
        audit_res = f_audit.result()

    return {
        "ok": True,
        "session_id": session_id,
        "diff": diff_text[:15_000],
        "isolated_tests": tests_res,
        "live_server_verification": http_res,
        "claim_audit": audit_res,
        "ledger": entry["ledger"],
    }


def tool_session_close(args: Dict[str, Any]) -> Dict[str, Any]:
    session_id = str(args.get("session_id", ""))
    promote = bool(args.get("promote", False))
    entry = SESSIONS.pop(session_id, None)
    if not entry:
        return {"ok": False, "error": f"Unknown session_id: {session_id}"}

    pf: PreflightSession = entry["preflight"]
    promoted_files: List[str] = []
    try:
        if promote:
            promoted_files = pf.snapshot_mgr.promote_to_source()
    finally:
        pf.close(keep_snapshot=False)
    return {"ok": True, "session_id": session_id, "promoted_files": promoted_files}


# ---------------------------------------------------------------------------
# MCP JSON-RPC 2.0 Transport Loop (stdio)
# ---------------------------------------------------------------------------

TOOLS_SCHEMA: List[Dict[str, Any]] = [
    {
        "name": "preflight_init",
        "description": "Create an isolated snapshot (git worktree/CoW), start & health-check the local server, and run static repo probes in parallel.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_root": {"type": "string", "default": "."},
                "user_prompt": {"type": "string", "default": ""},
                "start_server": {"type": "boolean", "default": True},
                "server_command": {"type": "array", "items": {"type": "string"}},
                "health_path": {"type": "string"},
                "server_timeout_sec": {"type": "number", "default": 25.0},
                "run_probes": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "codemode_exec",
        "description": "Execute a batched Python script against `ctx` (read, write, shell, http, parallel, server_logs, diff) inside the snapshot with real-time security guards.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "code": {"type": "string", "description": "Python code using `ctx` and assigning final output to `result`."},
            },
            "required": ["session_id", "code"],
        },
    },
    {
        "name": "verify_all",
        "description": "Run simultaneous verification: snapshot diff, isolated tamper-proof tests, live HTTP checks, and server traceback scan.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "test_command": {"type": "string"},
                "http_paths": {"type": "array", "items": {"type": "string"}},
                "assistant_draft": {"type": "string"},
                "benchmark_cmd": {"type": "string", "description": "Commande optionnelle de benchmark (AutoResearch) executee dans le snapshot avant promotion."}, "text_to_check": {"type": "string"},
            },
            "required": ["session_id"],
        },
    },
    {
        "name": "session_close",
        "description": "Optionally promote verified snapshot changes to the real repo, stop the local server process group, and remove the snapshot.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "promote": {"type": "boolean", "default": False},
            },
            "required": ["session_id"],
        },
    },
]

TOOL_DISPATCH: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {
    "preflight_init": tool_preflight_init,
    "codemode_exec": tool_codemode_exec,
    "verify_all": tool_verify_all,
    "session_close": tool_session_close,
}


def _send_jsonrpc(msg: Dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def serve_stdio() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue

        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if req_id is None:
            # JSON-RPC notification (e.g., notifications/initialized)
            continue

        if method == "initialize":
            _send_jsonrpc({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "deepthinkai-mcp", "version": "0.8.0"},
                    "capabilities": {"tools": {}},
                },
            })
        elif method == "tools/list":
            _send_jsonrpc({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": TOOLS_SCHEMA},
            })
        elif method == "tools/call":
            tool_name = params.get("name", "")
            tool_args = params.get("arguments") or {}
            handler = TOOL_DISPATCH.get(tool_name)
            if not handler:
                _send_jsonrpc({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"},
                })
                continue
            try:
                payload = handler(tool_args)
                text_out = json.dumps(payload, indent=2, ensure_ascii=False, default=repr)
                is_err = not payload.get("ok", True) if isinstance(payload, dict) and "ok" in payload else False
            except Exception as exc:
                text_out = json.dumps({"ok": False, "error": f"Internal MCP tool error: {exc}"}, ensure_ascii=False)
                is_err = True
            _send_jsonrpc({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": text_out}],
                    "isError": is_err,
                },
            })
        else:
            _send_jsonrpc({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not supported: {method}"},
            })




for _m_name in ("shell", "server_logs"):
    _orig_fn = getattr(CodeModeContext, _m_name, None)
    if callable(_orig_fn) and not getattr(_orig_fn, "_rtk_wrapped", False):
        def _make_rtk_wrapper(fn):
            def _wrapped(self, *a, **kw):
                res = fn(self, *a, **kw)
                if isinstance(res, str):
                    return _rtk_compress_logs(res)
                if isinstance(res, dict):
                    for k in ("stdout", "stderr", "output"):
                        if isinstance(res.get(k), str):
                            res[k] = _rtk_compress_logs(res[k])
                return res
            _wrapped._rtk_wrapped = True
            return _wrapped
        setattr(CodeModeContext, _m_name, _make_rtk_wrapper(_orig_fn))

if __name__ == "__main__":
    serve_stdio()
