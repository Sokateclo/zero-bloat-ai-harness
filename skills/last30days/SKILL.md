---
name: last30days
description: Recherche les retours terrain, bugs recents, correctifs et discussions techniques des 30 derniers jours sur GitHub et Hacker News avant d'implementer une bibliotheque ou de contourner une erreur.
---

# last30days : Retours terrain recents (30 jours)

Utilise cette competence lorsque tu travailles avec une bibliotheque recente, une erreur de build inconnue (Flutter/Gradle, Next.js, Supabase, ESP32, Python 3.14) ou une API qui evolue vite.

## Procedure

1. Execute le script local sans dependance externe :
   `python3 ~/.agents/skills/last30days/scripts/last30days.py "<requete technique>" --days 30 --limit 8`
2. Analyse les issues GitHub et discussions recentes remontees avant de proposer une version de package ou un contournement.
3. Si une solution validee est retenue, consigne-la dans `.ai-context/NAPKIN.md` via `save_lesson`.
