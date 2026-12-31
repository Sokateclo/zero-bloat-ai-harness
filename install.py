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
        raise RuntimeError("npm est introuvable. Installe Node.js 20+ avant de lancer install.py.")

    cm_dir = REPO_ROOT / "mcp-code-mode"
    if (cm_dir / "package.json").exists() and not (cm_dir / "node_modules").exists():
        print(f"[1/4] Installation des dependances Node dans {cm_dir}...")
        subprocess.run([npm_bin, "install"], cwd=str(cm_dir), check=True)
    else:
        print("[1/4] Dependances Node deja presentes.")

    if not find_bin("trail"):
        print(f"[1b/4] Installation globale de {TRAIL_NPM_PKG}...")
        subprocess.run([npm_bin, "install", "-g", TRAIL_NPM_PKG], check=True)

def install_skills():
    print("[2/4] Installation des skills...")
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
    print("[3/4] Configuration MCP (VS Code, Copilot, Codex, Antigravity)...")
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
    print("[4/4] Deploiement des regles globales unifiees...")
    rules_path = str((REPO_ROOT / "skills" / "deepthinkai" / "REGLES_REDACTION.md").resolve())
    rule_text = f"""# Protocole Unifie : Cadrage, Cartographie (Trail) et Execution Securisee (DeepThinkAI)

1. **Cadrage prealable (`grill-me` / `grill-with-docs` / `plannotator`)** : Avant d'ecrire du code, lis `CAHIER_DES_CHARGES.md`, `.ai-context/HANDOFF.md` et `.ai-context/NAPKIN.md`. Si une specification manque, pose 2 a 4 questions courtes. Pour un plan multi-fichiers complexe, propose une revue interactive avec `plannotator` avant d'ouvrir le snapshot.
2. **Triage, Veille et Cartographie (`code-mode` + `trail` + `last30days`)** :
   - Appelle `preflight_triage(project_path, task_goal)` en debut de session.
   - Interroge `trail` via `run_code` (`ask`, `skeleton`, `callers`, `map`, `blast`) avant de lire des fichiers entiers. Pour les binaires/APK, utilise `rea`.
   - Face a une erreur de build ou une API recente, lance le skill `last30days` avant de deviner un contournement.
3. **Modification isolee et anti-traces (`deepthinkai`)** :
   - Utilise `preflight_init` -> `codemode_exec` (`ctx.parallel`) pour toute modification de code.
   - Applique strictement `{rules_path}` et passe tout texte genere (documents, UI, Figma) dans `ctx.clean_text()`.
   - Utilise `archify` pour les diagrammes interactifs HTML et `office-pdf-docs` pour les fichiers Word, PowerPoint, Excel et PDF.
4. **Validation et Memoire** :
   - Appelle `verify_all` (`deepthinkai`) puis `verify_gate` (`code-mode`) avant de cloturer.
   - Enregistre toute regle durable via `save_lesson` (`NAPKIN.md` ou `GLOBAL_LESSONS.md`) et `trail note`.
"""
    for dest in (HOME / ".codex" / "AGENTS.md", HOME / ".gemini" / "GEMINI.md"):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(rule_text, encoding="utf-8")
    (REPO_ROOT / "AGENTS.md").write_text(rule_text, encoding="utf-8")

def main():
    print(f"=== Installation Zero-Bloat AI Harness ({platform.system()}) ===")
    ensure_dependencies()
    install_skills()
    configure_mcp()
    install_global_rules()
    print("\nInstallation terminee ! Recharge VS Code (Developer: Reload Window) et actualise MCP dans Antigravity.")

if __name__ == "__main__":
    main()
