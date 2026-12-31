---
name: plannotator
description: Ouvre une interface web locale interactive pour relire, annoter ligne par ligne et valider ou corriger un plan technique ou un diff avant execution.
---

# Plannotator : Revue visuelle interactive de plan ou diff

Utilise cette competence apres `grill-me` / `grill-with-docs` lorsque tu proposes un plan d'architecture multi-fichiers ou un diff important, afin que l'utilisateur puisse annoter precisement les lignes dans son navigateur.

## Procedure

1. Ecris le plan propose dans `.ai-context/PLAN_DRAFT.md` (ou exporte le diff dans `/tmp/plan_diff.patch`).
2. Lance le serveur local d'annotation en arriere-plan ou en attente :
   `python3 ~/.agents/skills/plannotator/scripts/plannotator.py --file .ai-context/PLAN_DRAFT.md --out .ai-context/PLAN_REVIEW.md`
3. Donne l'URL locale affichee (`http://127.0.0.1:<port>`) a l'utilisateur s'il ne s'ouvre pas automatiquement.
4. Une fois que l'utilisateur valide dans le navigateur, lis `.ai-context/PLAN_REVIEW.md`, integre toutes ses annotations ligne par ligne, puis ouvre le snapshot `preflight_init` (`deepthinkai`).
