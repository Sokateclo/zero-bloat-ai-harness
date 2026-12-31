# Zero-Bloat AI Harness (Windows & Linux)

Architecture unifiee pour agents de codage IA (VS Code, GitHub Copilot, Codex, Antigravity) concue pour garder une fenetre de contexte propre, securiser les modifications de code et conserver la memoire d'un projet d'un agent a l'autre, que vous utilisiez une offre gratuite ou un abonnement Pro.

## Pourquoi l'utiliser (offres gratuites et abonnements payants)

- **Moins de latence et de consommation de jetons** : le routeur `code-mode` charge les outils a la demande et s'appuie sur `trail` pour cartographier uniquement les fonctions utiles au lieu de lire tout le depot.
- **Logs terminal compresses (filtre RTK)** : les sorties repetitives de compilation et de tests sont fusionnees avant d'atteindre le modele, evitant de saturer le contexte et d'atteindre les plafonds horaires.
- **Modifications isolees et controlees (`deepthinkai`)** : chaque changement passe dans un `git worktree` temporaire avec blocage des suppressions non autorisees, alerte au-dela de 400 lignes modifiees et benchmark avant validation.
- **Continuite multi-agents et multi-OS** : `.ai-context/HANDOFF.md` et `NAPKIN.md` conservent l'etat exact du projet dans Git pour basculer entre Codex, Copilot et Antigravity (ou entre Windows et Linux) sans repartir de zero.
- **10 competences integrees** : `grill-me`, `plannotator`, `last30days`, `archify`, `office-pdf-docs`, `tdd-loop`, `systematic-debug`, `reverse-engineer-anything`, `deepthinkai`, `find-skills`.

## Installation en une commande (Windows PowerShell ou Linux)

Prerequis : Python 3.10+, Node.js 20+ et Git.

```bash
git clone https://github.com/Sokateclo/zero-bloat-ai-harness.git
cd zero-bloat-ai-harness
python install.py
```

Rechargez ensuite VS Code (`Ctrl+Shift+P` -> `Developer: Reload Window`).

## Documentation incluse

- Guide complet : `GUIDE_HARNESS_IA.pdf`
- Schema d'architecture interactif : ouvrez `docs/architecture-interactive.html` dans votre navigateur.
