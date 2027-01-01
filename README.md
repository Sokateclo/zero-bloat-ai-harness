# Zero-Bloat AI Harness (Windows & Linux)

Architecture unifiee pour agents de codage IA (VS Code, GitHub Copilot, Codex, Antigravity) concue pour garder une fenetre de contexte propre, securiser les modifications de code et conserver la memoire d'un projet d'un agent a l'autre, sur offre gratuite comme sur abonnement Pro.

## Pourquoi l'utiliser

- **Moins de latence et de consommation de jetons** : le routeur `code-mode` charge les outils a la demande et s'appuie sur `trail` pour cartographier uniquement les fonctions utiles au lieu de lire tout le depot.
- **Logs terminal compresses (filtre RTK)** : les sorties repetitives de compilation et de tests sont fusionnees avant d'atteindre le modele.
- **Modifications isolees et controlees (`deepthinkai`)** : chaque changement passe dans un `git worktree` temporaire avec blocage des suppressions non autorisees, alerte au-dela de 400 lignes modifiees et benchmark avant validation.
- **Continuite multi-agents et multi-OS** : `.ai-context/HANDOFF.md` et `NAPKIN.md` conservent l'etat exact du projet dans Git pour basculer entre Codex, Copilot et Antigravity (ou entre Windows et Linux) sans repartir de zero.

## Installation en une commande

Prerequis : Python 3.10+, Node.js 20+ et Git.

```bash
git clone https://github.com/Sokateclo/zero-bloat-ai-harness.git
cd zero-bloat-ai-harness
python install.py
```

Rechargez ensuite VS Code (`Ctrl+Shift+P` -> `Developer: Reload Window`).

## Compatibilite et limitations connues

| Composant | Statut | Details et limitations |
| :--- | :--- | :--- |
| **Ubuntu / Linux** | Teste | Support natif complet (`python3 install.py`). |
| **Windows 10/11 (PowerShell)** | Supporte | Configuration automatique via `%APPDATA%\Code\User\mcp.json` sans WSL requis. |
| **VS Code / GitHub Copilot** | Teste | MCP `code-mode`, `deepthinkai` et `figma` configures automatiquement. |
| **OpenAI Codex CLI / IDE** | Teste | Skills lies dans `~/.codex/skills` et configuration dans `~/.codex/config.toml`. |
| **Google Antigravity** | Teste | Skills et serveurs MCP configures dans `~/.gemini/antigravity/`. |
| **Cache `trail` (`graft/`)** | Local | L'index AST est local a chaque OS : lancez `trail build` apres un `git pull` entre Windows et Linux. |

## Benchmarks reproductibles

Executez le script de mesure inclus pour verifier la reduction de taille sur le depot et la compression des logs :

```bash
python3 scripts/benchmark.py
```

## Documentation incluse

- Guide complet : `GUIDE_HARNESS_IA.pdf`
- Schema d'architecture interactif : ouvrez `docs/architecture-interactive.html` dans votre navigateur.

## Licence

Code d'orchestration (`install.py`, `mcp-code-mode`, `mcp/server.py`, documentation) publie sous licence MIT. Les definitions de competences dans `skills/` conservent les attributions et conditions de leurs auteurs respectifs.
