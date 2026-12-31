#!/usr/bin/env python3
"""
DeepThinkAI v0.8.0 — Preflight Engine
Creates an isolated workspace snapshot (Git worktree + dirty state or CoW copy),
starts and health-checks the local dev server in a dedicated process group,
and runs static repository probes in parallel.

Standard library only (Python 3.9+).
"""

from __future__ import annotations

import atexit
import collections
import concurrent.futures
import dataclasses
import importlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple


_DELIMITER_RE = re.compile(r"</?deepthinkai_untrusted_data[^>]*>", re.IGNORECASE)


def wrap_untrusted_data(raw: str, source: str, max_chars: int = 12_000) -> str:
    """Wrap server logs or repo output in anti-injection delimiters."""
    cleaned = _DELIMITER_RE.sub("[REDACTED_TAG]", raw)
    if len(cleaned) > max_chars:
        cleaned = cleaned[-max_chars:]
        cleaned = f"...[truncated to last {max_chars} chars]...\n{cleaned}"
    safe_source = re.sub(r"[^a-zA-Z0-9_.:/-]", "_", source)
    return (
        f'<deepthinkai_untrusted_data source="{safe_source}">\n'
        f"{cleaned}\n"
        f"</deepthinkai_untrusted_data>"
    )


@dataclasses.dataclass
class SnapshotInfo:
    session_id: str
    source_root: str
    snapshot_path: str
    mode: str  # "git-worktree" | "cow-copy"
    base_commit: Optional[str]
    dirty_captured: bool
    linked_deps: List[str]
    created_ms: int

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class ServerInfo:
    status: str  # "healthy" | "crashed" | "timeout" | "no_server_detected" | "blocked_by_constraint"
    stack: str
    command: List[str]
    host: str
    port: int
    url: Optional[str]
    pid: Optional[int]
    pgid: Optional[int]
    startup_ms: int
    health_endpoint: Optional[str]
    http_status: Optional[int]
    logs_wrapped: str

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class PreflightReport:
    session_id: str
    snapshot: SnapshotInfo
    server: ServerInfo
    static_probes: Dict[str, Any]
    total_elapsed_ms: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "snapshot": self.snapshot.to_dict(),
            "server": self.server.to_dict(),
            "static_probes": self.static_probes,
            "total_elapsed_ms": self.total_elapsed_ms,
        }


class SnapshotManager:
    """Manages an isolated snapshot of the target repository."""

    RUNTIME_DEP_DIRS = ("node_modules", ".venv", "venv", "__pypackages__")

    def __init__(self, repo_root: Path, session_id: Optional[str] = None) -> None:
        self.repo_root = repo_root.resolve()
        if not self.repo_root.is_dir():
            raise FileNotFoundError(f"Target repository does not exist: {self.repo_root}")
        self.session_id = session_id or f"dt-{int(time.time())}-{uuid.uuid4().hex[:8]}"
        self.state_dir = self.repo_root / ".deepthinkai"
        self.snapshot_dir = self.state_dir / "snapshots" / self.session_id
        self._is_git = False
        self._cleaned = False

    def create(self) -> SnapshotInfo:
        t0 = time.monotonic()
        self.snapshot_dir.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_gitignore_entry()

        if self._check_git_repo():
            self._is_git = True
            return self._create_git_snapshot(t0)

        self._is_git = False
        return self._create_copy_snapshot(t0)

    def _ensure_gitignore_entry(self) -> None:
        git_info_exclude = self.repo_root / ".git" / "info" / "exclude"
        if git_info_exclude.parent.is_dir():
            existing = git_info_exclude.read_text(encoding="utf-8", errors="ignore") if git_info_exclude.exists() else ""
            if ".deepthinkai/" not in existing:
                with git_info_exclude.open("a", encoding="utf-8") as fh:
                    prefix = "\n" if existing and not existing.endswith("\n") else ""
                    fh.write(f"{prefix}.deepthinkai/\n")

    def _check_git_repo(self) -> bool:
        res = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=str(self.repo_root),
            capture_output=True,
            text=True,
        )
        return res.returncode == 0 and res.stdout.strip() == "true"

    def _has_head_commit(self) -> bool:
        res = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=str(self.repo_root),
            capture_output=True,
            text=True,
        )
        return res.returncode == 0

    def _create_git_snapshot(self, t0: float) -> SnapshotInfo:
        if not self._has_head_commit():
            return self._create_copy_snapshot(t0)

        head_sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=str(self.repo_root),
            text=True,
        ).strip()

        subprocess.run(
            ["git", "worktree", "add", "--detach", "--force", str(self.snapshot_dir), head_sha],
            cwd=str(self.repo_root),
            check=True,
            capture_output=True,
            text=True,
        )

        status_out = subprocess.check_output(
            ["git", "status", "--porcelain"],
            cwd=str(self.repo_root),
            text=True,
        )
        dirty_captured = False
        if status_out.strip():
            fd, tmp_index_path = tempfile.mkstemp(prefix="dt_idx_", dir=str(self.state_dir))
            os.close(fd)
            try:
                os.unlink(tmp_index_path)
                env = os.environ.copy()
                env["GIT_INDEX_FILE"] = tmp_index_path
                env["GIT_WORK_TREE"] = str(self.repo_root)

                subprocess.run(["git", "read-tree", head_sha], cwd=str(self.repo_root), env=env, check=True, capture_output=True)
                subprocess.run(["git", "add", "-A"], cwd=str(self.repo_root), env=env, check=True, capture_output=True)
                tree_sha = subprocess.check_output(["git", "write-tree"], cwd=str(self.repo_root), env=env, text=True).strip()
                subprocess.run(["git", "read-tree", "--reset", "-u", tree_sha], cwd=str(self.snapshot_dir), check=True, capture_output=True)
                dirty_captured = True
            finally:
                if os.path.exists(tmp_index_path):
                    os.unlink(tmp_index_path)

        linked_deps = self._link_runtime_deps()
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        return SnapshotInfo(
            session_id=self.session_id,
            source_root=str(self.repo_root),
            snapshot_path=str(self.snapshot_dir),
            mode="git-worktree",
            base_commit=head_sha,
            dirty_captured=dirty_captured,
            linked_deps=linked_deps,
            created_ms=elapsed_ms,
        )

    def _create_copy_snapshot(self, t0: float) -> SnapshotInfo:
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        for entry in self.repo_root.iterdir():
            if entry.name in {".deepthinkai", ".git"}:
                continue
            dest = self.snapshot_dir / entry.name
            if entry.is_dir() and entry.name in self.RUNTIME_DEP_DIRS:
                os.symlink(entry, dest)
                continue
            if shutil.which("cp") and sys.platform.startswith("linux"):
                subprocess.run(["cp", "-a", "--reflink=auto", str(entry), str(dest)], check=True, capture_output=True)
            elif entry.is_dir():
                shutil.copytree(entry, dest, symlinks=True)
            else:
                shutil.copy2(entry, dest)

        linked_deps = [d for d in self.RUNTIME_DEP_DIRS if (self.snapshot_dir / d).is_symlink()]
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        return SnapshotInfo(
            session_id=self.session_id,
            source_root=str(self.repo_root),
            snapshot_path=str(self.snapshot_dir),
            mode="cow-copy",
            base_commit=None,
            dirty_captured=True,
            linked_deps=linked_deps,
            created_ms=elapsed_ms,
        )

    def _link_runtime_deps(self) -> List[str]:
        linked: List[str] = []
        candidate_dirs = [self.repo_root] + [
            d for d in self.repo_root.iterdir()
            if d.is_dir() and d.name not in {".git", ".deepthinkai", *self.RUNTIME_DEP_DIRS}
        ]
        for base in candidate_dirs:
            rel_base = base.relative_to(self.repo_root)
            for dep_name in self.RUNTIME_DEP_DIRS:
                src_dep = base / dep_name
                dst_dep = self.snapshot_dir / rel_base / dep_name
                if src_dep.exists() and not dst_dep.exists():
                    dst_dep.parent.mkdir(parents=True, exist_ok=True)
                    os.symlink(src_dep, dst_dep)
                    linked.append(str(rel_base / dep_name) if str(rel_base) != "." else dep_name)
            for env_file in base.glob(".env*"):
                if env_file.is_file() and not env_file.name.endswith(".example"):
                    dst_env = self.snapshot_dir / rel_base / env_file.name
                    if not dst_env.exists():
                        dst_env.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(env_file, dst_env)
        return linked

    def diff(self) -> str:
        if not self.snapshot_dir.exists():
            return ""
        if self._is_git:
            res = subprocess.run(["git", "status", "--porcelain"], cwd=str(self.snapshot_dir), capture_output=True, text=True)
            diff_res = subprocess.run(["git", "diff"], cwd=str(self.snapshot_dir), capture_output=True, text=True)
            return f"STATUS:\n{res.stdout}\nDIFF:\n{diff_res.stdout}"
        res = subprocess.run(
            ["diff", "-ruN", "--exclude=.deepthinkai", "--exclude=.git", str(self.repo_root), str(self.snapshot_dir)],
            capture_output=True,
            text=True,
        )
        return res.stdout

    def promote_to_source(self) -> List[str]:
        """Copy modified/added files from the verified snapshot back to source_root."""
        copied: List[str] = []
        if not self.snapshot_dir.exists():
            return copied
        ignore_names = {".git", ".deepthinkai", *self.RUNTIME_DEP_DIRS}
        for root_str, dirs, files in os.walk(self.snapshot_dir):
            rel_root = Path(root_str).relative_to(self.snapshot_dir)
            dirs[:] = [d for d in dirs if d not in ignore_names and not (Path(root_str) / d).is_symlink()]
            for fname in files:
                if fname in ignore_names:
                    continue
                rel_file = rel_root / fname
                src_f = self.snapshot_dir / rel_file
                if src_f.is_symlink() or not src_f.is_file():
                    continue
                dst_f = self.repo_root / rel_file
                if dst_f.is_dir():
                    continue
                if not dst_f.exists() or src_f.read_bytes() != dst_f.read_bytes():
                    dst_f.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_f, dst_f)
                    copied.append(str(rel_file))
        return copied

    def cleanup(self) -> None:
        if self._cleaned:
            return
        self._cleaned = True
        if self._is_git and self.snapshot_dir.exists():
            subprocess.run(["git", "worktree", "remove", "--force", str(self.snapshot_dir)], cwd=str(self.repo_root), capture_output=True)
        if self.snapshot_dir.exists():
            shutil.rmtree(self.snapshot_dir, ignore_errors=True)


class StackDetector:
    """Detects web/API framework at repo root or depth-1 service folders."""

    SKIP_DIRS = {".git", ".deepthinkai", "node_modules", ".venv", "venv", "__pycache__", "firmware", "esp32", "arduino", "docs", "tests", "test"}
    PRIORITY_SUBDIRS = ("server", "backend", "api", "web", "client", "frontend", "app", "src")

    @classmethod
    def detect(cls, root: Path, port: int, host: str = "127.0.0.1") -> Optional[Tuple[str, List[str], str, Path]]:
        candidates: List[Path] = [root]
        subdirs = [d for d in sorted(root.iterdir()) if d.is_dir() and d.name not in cls.SKIP_DIRS and not d.name.startswith(".")]
        subdirs.sort(key=lambda d: (0 if d.name.lower() in cls.PRIORITY_SUBDIRS else 1, d.name))
        candidates.extend(subdirs)

        for folder in candidates:
            hit = cls._detect_in_dir(root, folder, port, host)
            if hit:
                return hit
        return None

    @classmethod
    def _detect_in_dir(cls, repo_root: Path, folder: Path, port: int, host: str) -> Optional[Tuple[str, List[str], str, Path]]:
        pkg_json = folder / "package.json"
        if pkg_json.is_file():
            node_hit = cls._detect_node(folder, pkg_json, port, host)
            if node_hit:
                return (*node_hit, folder)

        if (folder / "manage.py").is_file():
            py = cls._find_python(repo_root, folder)
            return ("django", [py, "manage.py", "runserver", f"{host}:{port}", "--noreload"], "/", folder)

        py_stack = cls._detect_python_web(repo_root, folder, port, host)
        if py_stack:
            return (*py_stack, folder)

        if (folder / "index.html").is_file():
            py = cls._find_python(repo_root, folder)
            return ("static-html", [py, "-m", "http.server", str(port), "--bind", host], "/", folder)

        return None

    @staticmethod
    def _find_python(repo_root: Path, folder: Path) -> str:
        for base in (folder, repo_root):
            for candidate in (base / ".venv" / "bin" / "python", base / "venv" / "bin" / "python"):
                if candidate.exists():
                    return str(candidate)
        return sys.executable or "python3"

    @classmethod
    def _detect_node(cls, root: Path, pkg_json: Path, port: int, host: str) -> Optional[Tuple[str, List[str], str]]:
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8"))
        except Exception:
            return None

        scripts = data.get("scripts") or {}
        deps = {**(data.get("dependencies") or {}), **(data.get("devDependencies") or {})}
        pm = "pnpm" if (root / "pnpm-lock.yaml").exists() else (
            "yarn" if (root / "yarn.lock").exists() else (
                "bun" if (root / "bun.lockb").exists() else "npm"
            )
        )
        run_prefix = [pm] if pm in {"yarn", "pnpm", "bun"} else ["npm", "run"]
        script_name = "dev" if "dev" in scripts else ("start" if "start" in scripts else None)

        if not script_name:
            for entry in ("server.js", "index.js", "app.js"):
                if (root / entry).is_file():
                    return ("node-entry", ["node", entry], "/")
            return None

        if "next" in deps:
            extra = ["--", "-p", str(port), "-H", host] if pm == "npm" else ["-p", str(port), "-H", host]
            return ("nextjs", [*run_prefix, script_name, *extra], "/")
        if "vite" in deps:
            extra = ["--", "--port", str(port), "--host", host] if pm == "npm" else ["--port", str(port), "--host", host]
            return ("vite", [*run_prefix, script_name, *extra], "/")

        return (f"node-{pm}", [*run_prefix, script_name], "/")

    @classmethod
    def _detect_python_web(cls, repo_root: Path, root: Path, port: int, host: str) -> Optional[Tuple[str, List[str], str]]:
        py = cls._find_python(repo_root, root)
        for mod_file in ("main.py", "app.py", "server.py", "run.py", "api.py", "wsgi.py", "asgi.py"):
            candidate = root / mod_file
            if candidate.is_file():
                content = candidate.read_text(encoding="utf-8", errors="ignore")
                mod_path = mod_file[:-3]
                if "FastAPI(" in content:
                    return ("fastapi", [py, "-m", "uvicorn", f"{mod_path}:app", "--host", host, "--port", str(port)], "/docs")
                if "Flask(" in content:
                    return ("flask", [py, "-m", "flask", "--app", mod_path, "run", "--host", host, "--port", str(port)], "/")
                if "uvicorn.run" in content or "app.run(" in content or "HTTPServer" in content:
                    return ("python-server", [py, mod_file], "/")
        return None


class LocalServerManager:
    """Starts, monitors, health-checks, and cleanly terminates a local server in the snapshot."""

    def __init__(self, snapshot_dir: Path, host: str = "127.0.0.1", log_lines: int = 400) -> None:
        self.snapshot_dir = snapshot_dir
        self.host = host
        self.proc: Optional[subprocess.Popen[str]] = None
        self.pgid: Optional[int] = None
        self.port: int = 0
        self.url: Optional[str] = None
        self.stack: str = "none"
        self.command: List[str] = []
        self.health_path: str = "/"
        self._logs: Deque[str] = collections.deque(maxlen=log_lines)
        self._reader_thread: Optional[threading.Thread] = None

    @staticmethod
    def allocate_free_port(host: str = "127.0.0.1") -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host, 0))
            return int(s.getsockname()[1])

    def start_and_wait(
        self,
        custom_command: Optional[List[str]] = None,
        health_path: Optional[str] = None,
        timeout_sec: float = 15.0,
        blocked_constraints: Optional[List[str]] = None,
    ) -> ServerInfo:
        t0 = time.monotonic()
        constraints = set(blocked_constraints or [])
        if "no_execution" in constraints:
            return ServerInfo(
                status="blocked_by_constraint",
                stack="blocked",
                command=[],
                host=self.host,
                port=0,
                url=None,
                pid=None,
                pgid=None,
                startup_ms=0,
                health_endpoint=None,
                http_status=None,
                logs_wrapped=wrap_untrusted_data("Blocked by active constraint: no_execution", "preflight:server"),
            )

        self.port = self.allocate_free_port(self.host)

        run_cwd = self.snapshot_dir
        if custom_command:
            self.stack = "custom"
            self.command = [part.replace("{port}", str(self.port)).replace("{host}", self.host) for part in custom_command]
            self.health_path = health_path or "/"
        else:
            detected = StackDetector.detect(self.snapshot_dir, self.port, self.host)
            if not detected:
                return ServerInfo(
                    status="no_server_detected",
                    stack="none",
                    command=[],
                    host=self.host,
                    port=0,
                    url=None,
                    pid=None,
                    pgid=None,
                    startup_ms=int((time.monotonic() - t0) * 1000),
                    health_endpoint=None,
                    http_status=None,
                    logs_wrapped=wrap_untrusted_data("No web/API server entrypoint detected.", "preflight:server"),
                )
            self.stack, self.command, detected_health, run_cwd = detected
            self.health_path = health_path or detected_health

        env = os.environ.copy()
        env["PORT"] = str(self.port)
        env["HOST"] = self.host
        env["CI"] = "true"
        env["BROWSER"] = "none"
        env["npm_config_verify_deps_before_run"] = "false"
        env["pnpm_config_verify_deps_before_run"] = "false"

        self.proc = subprocess.Popen(
            self.command,
            cwd=str(run_cwd),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            start_new_session=True,
        )
        if hasattr(os, "getpgid"):
            try:
                self.pgid = os.getpgid(self.proc.pid)
            except ProcessLookupError:
                self.pgid = None

        self._reader_thread = threading.Thread(target=self._drain_logs, daemon=True)
        self._reader_thread.start()

        candidate_url = f"http://{self.host}:{self.port}"
        health_url = f"{candidate_url}{self.health_path if self.health_path.startswith('/') else '/' + self.health_path}"
        status, http_code = self._wait_until_healthy(health_url, timeout_sec)
        self.url = candidate_url if status == "healthy" else None
        elapsed_ms = int((time.monotonic() - t0) * 1000)

        return ServerInfo(
            status=status,
            stack=self.stack,
            command=self.command,
            host=self.host,
            port=self.port,
            url=self.url,
            pid=self.proc.pid,
            pgid=self.pgid,
            startup_ms=elapsed_ms,
            health_endpoint=health_url,
            http_status=http_code,
            logs_wrapped=self.get_wrapped_logs(),
        )

    def _drain_logs(self) -> None:
        if not self.proc or not self.proc.stdout:
            return
        try:
            for line in self.proc.stdout:
                self._logs.append(line.rstrip("\n"))
        except Exception:
            pass

    def _wait_until_healthy(self, health_url: str, timeout_sec: float) -> Tuple[str, Optional[int]]:
        deadline = time.monotonic() + timeout_sec
        while time.monotonic() < deadline:
            if self.proc and self.proc.poll() is not None:
                time.sleep(0.05)
                return ("crashed", None)
            if self._tcp_open():
                code = self._http_probe(health_url)
                if code is not None:
                    return ("healthy", code)
            time.sleep(0.15)
        return ("timeout", None)

    def _tcp_open(self) -> bool:
        try:
            with socket.create_connection((self.host, self.port), timeout=0.25):
                return True
        except OSError:
            return False

    @staticmethod
    def _http_probe(url: str) -> Optional[int]:
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=0.8) as resp:
                return int(resp.getcode())
        except urllib.error.HTTPError as err:
            return int(err.code)
        except Exception:
            return None

    def raw_logs(self) -> List[str]:
        return list(self._logs)

    def get_wrapped_logs(self) -> str:
        return wrap_untrusted_data("\n".join(self._logs), f"local_server:{self.stack}:{self.port}")

    def stop(self) -> None:
        if not self.proc:
            return
        try:
            if self.pgid and hasattr(os, "killpg"):
                os.killpg(self.pgid, signal.SIGTERM)
            else:
                self.proc.terminate()
            self.proc.wait(timeout=3.0)
        except Exception:
            try:
                if self.pgid and hasattr(os, "killpg"):
                    os.killpg(self.pgid, signal.SIGKILL)
                else:
                    self.proc.kill()
            except Exception:
                pass
        finally:
            self.proc = None


def run_static_probes_parallel(snapshot_dir: Path) -> Dict[str, Any]:
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)

    probe_specs: List[Tuple[str, str, str]] = [
        ("datascan", "datascan", "scan_directory"),
        ("probe_tests", "probe_tests", "scan_tests"),
        ("probe_docs", "probe_docs", "scan_docs"),
        ("coverage", "coverage", "check_coverage"),
    ]

    def _invoke(label: str, mod_name: str, fn_name: str) -> Tuple[str, Any]:
        try:
            mod = importlib.import_module(mod_name)
            fn: Optional[Callable[..., Any]] = getattr(mod, fn_name, None)
            if callable(fn):
                return (label, fn(str(snapshot_dir)))
            return (label, {"status": "skipped", "reason": f"{fn_name} not found"})
        except ImportError:
            return (label, {"status": "skipped", "reason": f"{mod_name} not installed"})
        except Exception as exc:
            return (label, {"status": "error", "error": str(exc)})

    results: Dict[str, Any] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(_invoke, lbl, m, f) for lbl, m, f in probe_specs]
        for fut in concurrent.futures.as_completed(futures):
            lbl, out = fut.result()
            results[lbl] = out
    return results


class PreflightSession:
    """Holds live state for an active DeepThinkAI MCP session."""

    def __init__(self, repo_root: Path, session_id: Optional[str] = None) -> None:
        self.repo_root = repo_root.resolve()
        self.snapshot_mgr = SnapshotManager(self.repo_root, session_id=session_id)
        self.server_mgr: Optional[LocalServerManager] = None
        self.report: Optional[PreflightReport] = None
        atexit.register(self.close)

    def initialize(
        self,
        start_server: bool = True,
        custom_command: Optional[List[str]] = None,
        health_path: Optional[str] = None,
        server_timeout_sec: float = 15.0,
        run_probes: bool = True,
        blocked_constraints: Optional[List[str]] = None,
    ) -> PreflightReport:
        t0 = time.monotonic()
        snap_info = self.snapshot_mgr.create()
        snap_path = Path(snap_info.snapshot_path)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            if start_server:
                self.server_mgr = LocalServerManager(snap_path)
                srv_future = pool.submit(
                    self.server_mgr.start_and_wait,
                    custom_command,
                    health_path,
                    server_timeout_sec,
                    blocked_constraints,
                )
            else:
                srv_future = None

            probes_future = pool.submit(run_static_probes_parallel, snap_path) if run_probes else None

            if srv_future is not None:
                srv_info = srv_future.result()
            else:
                srv_info = ServerInfo(
                    status="disabled",
                    stack="none",
                    command=[],
                    host="127.0.0.1",
                    port=0,
                    url=None,
                    pid=None,
                    pgid=None,
                    startup_ms=0,
                    health_endpoint=None,
                    http_status=None,
                    logs_wrapped=wrap_untrusted_data("Server auto-start disabled.", "preflight:server"),
                )

            static_out = probes_future.result() if probes_future is not None else {}

        total_ms = int((time.monotonic() - t0) * 1000)
        self.report = PreflightReport(
            session_id=snap_info.session_id,
            snapshot=snap_info,
            server=srv_info,
            static_probes=static_out,
            total_elapsed_ms=total_ms,
        )
        return self.report

    def close(self, keep_snapshot: bool = False) -> None:
        if self.server_mgr:
            self.server_mgr.stop()
            self.server_mgr = None
        if not keep_snapshot:
            self.snapshot_mgr.cleanup()


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="DeepThinkAI v0.8.0 Preflight (Snapshot + Auto Local Server)")
    parser.add_argument("repo", nargs="?", default=".", help="Path to target repository")
    parser.add_argument("--no-server", action="store_true", help="Create snapshot and run probes without starting server")
    parser.add_argument("--no-probes", action="store_true", help="Skip static repository probes")
    parser.add_argument("--cmd", nargs="+", help="Custom server command (supports {port} and {host} placeholders)")
    parser.add_argument("--health-path", default=None, help="HTTP healthcheck path (e.g. /health)")
    parser.add_argument("--timeout", type=float, default=15.0, help="Server healthcheck timeout in seconds")
    parser.add_argument("--keep-alive", action="store_true", help="Keep server and snapshot running until Ctrl+C")
    args = parser.parse_args()

    session = PreflightSession(Path(args.repo))
    try:
        report = session.initialize(
            start_server=not args.no_server,
            custom_command=args.cmd,
            health_path=args.health_path,
            server_timeout_sec=args.timeout,
            run_probes=not args.no_probes,
        )
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))

        if args.keep_alive:
            print("\n[Preflight] Server & snapshot active. Press Ctrl+C to stop and clean up.", file=sys.stderr)
            while True:
                time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        if not args.keep_alive:
            session.close(keep_snapshot=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
