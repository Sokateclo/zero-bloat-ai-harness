# Zero-Bloat AI Harness (Windows & Linux)

Architecture unifiee pour agents de codage IA (VS Code, GitHub Copilot, Codex, Antigravity) concue pour economiser les quotas gratuits, eviter la saturation du contexte et conserver la memoire d'un projet d'une IA a l'autre.

## Composants inclus

- `code-mode` (Node.js) : routeur MCP unique regroupant `trail` (cartographie du code), `rea` (retro-ingenierie binaire/APK), `chrome-devtools` et `memory`, avec compression des logs terminal (RTK).
- `deepthinkai` (Python) : execution isolee dans un `git worktree` temporaire, garde anti-suppression, nettoyage typographique (`REGLES_REDACTION.md`), alerte anti-inflation (> 400 lignes) et benchmark avant promotion.
- `10 skills` prets a l'emploi : `grill-me`, `plannotator`, `last30days`, `archify`, `office-pdf-docs`, `tdd-loop`, `systematic-debug`, `reverse-engineer-anything`, `deepthinkai`, `find-skills`.

## Installation en une commande (Windows PowerShell ou Linux)

Prerequis : Python 3.10+, Node.js 20+ et Git (`install.py` installe automatiquement les dependances Node et le paquet `@trailhq/trail-code`).

```bash
git clone https://github.com/Sokateclo/zero-bloat-ai-harness.git
cd zero-bloat-ai-harness
python install.py
```

Rechargez ensuite VS Code (`Ctrl+Shift+P` -> `Developer: Reload Window`).

## Relayer un projet entre Windows, Linux et plusieurs IA gratuites

1. Chaque projet partage `.ai-context/HANDOFF.md` (etat actuel) et `.ai-context/NAPKIN.md` (regles et bugs resolus) via Git.
2. Quand vous changez de machine ou atteignez la limite d'une IA gratuite, faites `git pull` puis `trail build` : le nouvel agent reprend exactement au point d'arret sans relire tout le depot.

## Documentation visuelle

- Guide complet : `GUIDE_HARNESS_IA.pdf`
- Schema d'architecture interactif : ouvrez `docs/architecture-interactive.html` dans votre navigateur.
