# Zero-Bloat AI Harness (Windows & Linux)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/OS-Windows%20%7C%20Linux-informational)](#one-command-installation)
[![MCP Router](https://img.shields.io/badge/MCP-code--mode%20%2B%20trail-success)](#why-use-it)

> **One lightweight harness for VS Code, GitHub Copilot, Codex, and Antigravity.**  
> Maps code structure locally without bloating your context window, isolates every edit inside a temporary `git worktree`, and preserves project state in Git (`.ai-context/HANDOFF.md`) so you can switch agents or operating systems mid-task.

## Why Use It

- **Lower latency and token usage:** The `code-mode` MCP router exposes 5 compact tools on demand and uses `@trailhq/trail-code` to map AST skeletons and callers locally instead of reading entire files.
- **Compressed terminal logs (RTK filter):** Strips ANSI codes and collapses repetitive build or test lines before they reach the model.
- **Isolated, guarded edits (`deepthinkai`):** Runs changes inside a temporary `git worktree` with unauthorized deletion blocks, a 400-line diff bloat warning, and benchmark verification before promotion.
- **Cross-agent and cross-OS continuity:** `.ai-context/HANDOFF.md` and `NAPKIN.md` travel with Git so you can move between Codex, Copilot, and Antigravity (or Windows and Linux) without re-explaining your codebase.
- **10 built-in workflow skills:** `grill-me`, `plannotator`, `last30days`, `archify`, `office-pdf-docs`, `tdd-loop`, `systematic-debug`, `reverse-engineer-anything`, `deepthinkai`, and `find-skills`.

## One-Command Installation

Prerequisites: **Python 3.10+**, **Node.js 20+**, and **Git**.

```bash
git clone https://github.com/Sokateclo/zero-bloat-ai-harness.git
cd zero-bloat-ai-harness
python install.py
```

Then reload VS Code (`Ctrl+Shift+P` -> `Developer: Reload Window`).

## Compatibility & Known Limitations

| Component | Status | Notes & Limitations |
| :--- | :--- | :--- |
| **Ubuntu / Linux** | Tested | Full native support (`python3 install.py`). |
| **Windows 10/11 (PowerShell)** | Supported | Auto-configures `%APPDATA%\Code\User\mcp.json` without requiring WSL. |
| **VS Code / GitHub Copilot** | Tested | Configures `code-mode`, `deepthinkai`, and `figma` MCP servers automatically. |
| **OpenAI Codex CLI / IDE** | Tested | Installs skills into `~/.codex/skills` and updates `~/.codex/config.toml`. |
| **Google Antigravity** | Tested | Installs skills and MCP servers into `~/.gemini/antigravity/`. |
| **Trail AST cache (`graft/`)** | Local | The AST index is OS-specific; run `trail build` after `git pull` when switching between Windows and Linux. |

## Reproducible Benchmarks

Measured directly on this repository via `python3 scripts/benchmark.py`:

| Metric | Raw Input | Harness Output | Reduction | Runtime |
| :--- | :--- | :--- | :--- | :--- |
| **AST Skeleton Mapping** (8 Python files) | 82,305 chars (~20,576 tokens) | 1,541 chars (~385 tokens) | **-98.1%** | 8.83 ms |
| **RTK Terminal Log Compression** (120 lines) | 6,719 chars (120 lines) | 105 chars (2 lines) | **-98.4%** | 0.31 ms |

![Reproducible Benchmark Output](docs/screenshots/benchmark.png)

## Documentation

- **Full Setup & Workflow Guide:** [`USER_GUIDE.pdf`](USER_GUIDE.pdf)
- **Interactive Architecture Diagram:** Open [`docs/architecture-interactive.html`](docs/architecture-interactive.html) in your browser.

## License

Core orchestration code (`install.py`, `mcp-code-mode`, `mcp/server.py`, scripts, and documentation) is licensed under the [MIT License](LICENSE). Bundled skill definitions in `skills/` retain their respective attributions and terms.
