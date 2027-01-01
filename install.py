#!/usr/bin/env python3
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
HOME = Path.home()
IS_WIN = os.name == "nt"
TRAIL_NPM_PKG = "@trailhq/trail-code"


def find_bin(name: str) -> str:
    candidates = [f"{name}.cmd", f"{name}.exe", name] if IS_WIN else [name]
    for c in candidates:
        found = shutil.which(c)
        if found:
            return str(Path(found).resolve())
    return ""


def ensure_dependencies():
    npm_bin = find_bin("npm")
    if not npm_bin:
        raise RuntimeError("npm not found. Please install Node.js 20+ before running install.py.")

    cm_dir = REPO_ROOT / "mcp-code-mode"
    if (cm_dir / "package.json").exists() and not (cm_dir / "node_modules").exists():
        print(f"[1/4] Installing Node dependencies in {cm_dir}...")
        subprocess.run([npm_bin, "install"], cwd=str(cm_dir), check=True)
    else:
        print("[1/4] Node dependencies already installed.")

    if not find_bin("trail"):
        print(f"[1b/4] Installing {TRAIL_NPM_PKG} globally...")
        subprocess.run([npm_bin, "install", "-g", TRAIL_NPM_PKG], check=True)


def install_skills():
    print("[2/4] Installing 10 workflow skills...")
    src_skills = REPO_ROOT / "skills"
    targets = [
        HOME / ".agents" / "skills",
        HOME / ".codex" / "skills",
        HOME / ".gemini" / "antigravity" / "skills",
    ]
    for target_root in targets:
        target_root.mkdir(parents=True, exist_ok=True)
        for item in src_skills.iterdir():
            if not item.is_dir():
                continue
            dest = target_root / item.name
            if dest.is_symlink() or dest.is_file():
                dest.unlink()
            elif dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(item, dest, ignore=shutil.ignore_patterns(".venv", "__pycache__"))


def write_json_merge(path: Path, top_key: str, servers: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data.setdefault(top_key, {}).update(servers)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def configure_mcp():
    print("[3/4] Configuring MCP servers (VS Code, Copilot, Codex, Antigravity)...")
    py_bin = str(Path(sys.executable).resolve())
    node_bin = find_bin("node") or "node"
    trail_bin = find_bin("trail") or ("trail.cmd" if IS_WIN else "trail")
    cm_entry = str((REPO_ROOT / "mcp-code-mode" / "index.js").resolve())
    dt_entry = str((REPO_ROOT / "mcp" / "server.py").resolve())
    repo_str = str(REPO_ROOT)

    vscode_mcp = (
        Path(os.environ.get("APPDATA", HOME / "AppData" / "Roaming")) / "Code" / "User" / "mcp.json"
        if IS_WIN
        else HOME / ".config" / "Code" / "User" / "mcp.json"
    )
    write_json_merge(vscode_mcp, "servers", {
        "code-mode": {"type": "stdio", "command": node_bin, "args": [cm_entry], "env": {"TRAIL_BIN": trail_bin}},
        "deepthinkai": {"type": "stdio", "command": py_bin, "args": [dt_entry], "env": {"PYTHONPATH": repo_str}},
        "figma": {"type": "http", "url": "https://mcp.figma.com/mcp"},
    })

    write_json_merge(HOME / ".copilot" / "mcp-config.json", "mcpServers", {
        "code-mode": {"type": "stdio", "command": node_bin, "args": [cm_entry], "env": {"TRAIL_BIN": trail_bin}, "tools": ["*"]},
        "deepthinkai": {"command": py_bin, "args": [dt_entry], "env": {"PYTHONPATH": repo_str}},
    })

    write_json_merge(HOME / ".gemini" / "antigravity" / "mcp_config.json", "mcpServers", {
        "code-mode": {"command": node_bin, "args": [cm_entry], "env": {"TRAIL_BIN": trail_bin}},
        "deepthinkai": {"command": py_bin, "args": [dt_entry], "env": {"PYTHONPATH": repo_str}},
        "figma": {"serverUrl": "https://mcp.figma.com/mcp"},
    })

    codex_cfg = HOME / ".codex" / "config.toml"
    codex_cfg.parent.mkdir(parents=True, exist_ok=True)
    existing = codex_cfg.read_text(encoding="utf-8") if codex_cfg.exists() else ""
    if "[mcp_servers.code-mode]" not in existing:
        block = f"""
[mcp_servers.code-mode]
command = {json.dumps(node_bin)}
args = [{json.dumps(cm_entry)}]
env = {{ TRAIL_BIN = {json.dumps(trail_bin)} }}

[mcp_servers.deepthinkai]
command = {json.dumps(py_bin)}
args = [{json.dumps(dt_entry)}]
env = {{ PYTHONPATH = {json.dumps(repo_str)} }}

[mcp_servers.figma]
url = "https://mcp.figma.com/mcp"
"""
        codex_cfg.write_text(existing.rstrip() + "\n" + block, encoding="utf-8")


def install_global_rules():
    print("[4/4] Deploying unified global agent instructions...")
    rules_path = str((REPO_ROOT / "skills" / "deepthinkai" / "REGLES_REDACTION.md").resolve())
    rule_text = f"""# Unified Protocol: Scoping, AST Mapping (Trail), and Isolated Execution (DeepThinkAI)

1. **Upfront Scoping (`grill-me` / `plannotator`)**: Before writing code, read `CAHIER_DES_CHARGES.md`, `.ai-context/HANDOFF.md`, and `.ai-context/NAPKIN.md`. Ask 2 to 4 concise clarifying questions if specs are missing. For multi-file plans, offer an interactive review with `plannotator` before opening a worktree snapshot.
2. **Triage, Recent Issue Lookup, and Mapping (`code-mode` + `trail` + `last30days`)**:
   - Call `preflight_triage(project_path, task_goal)` at the start of each session.
   - Query `trail` via `run_code` (`ask`, `skeleton`, `callers`, `map`, `blast`) before reading full files. Use `rea` for native binaries or APKs.
   - On unfamiliar build errors or recent API changes, run `last30days` before guessing workarounds.
3. **Isolated Edits & Typography Hygiene (`deepthinkai`)**:
   - Use `preflight_init` -> `codemode_exec` (`ctx.parallel`) for code edits.
   - Enforce `{rules_path}` and sanitize generated prose through `ctx.clean_text()`.
   - Use `archify` for interactive HTML architecture diagrams and `office-pdf-docs` for Word, PowerPoint, Excel, and PDF deliverables.
4. **Verification & Shared Memory**:
   - Run `verify_all` (`deepthinkai`) followed by `verify_gate` (`code-mode`) before closing.
   - Persist durable project lessons via `save_lesson` (`NAPKIN.md` or `GLOBAL_LESSONS.md`) and `trail note`.
"""
    for dest in (HOME / ".codex" / "AGENTS.md", HOME / ".gemini" / "GEMINI.md"):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(rule_text, encoding="utf-8")
    (REPO_ROOT / "AGENTS.md").write_text(rule_text, encoding="utf-8")


def main():
    print(f"=== Installing Zero-Bloat AI Harness ({platform.system()}) ===")
    ensure_dependencies()
    install_skills()
    configure_mcp()
    install_global_rules()
    print("\nInstallation complete! Reload VS Code (Developer: Reload Window) and refresh MCP servers in Antigravity.")


if __name__ == "__main__":
    main()
