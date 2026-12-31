---
name: tdd-loop
description: Developpement pilote par les tests (Red-Green-Refactor) dans un snapshot isole DeepThinkAI.
---

# Boucle TDD (Red - Green - Refactor)

Applique ce cycle strict pour toute nouvelle logique metier, route API ou correction de bug :

1. Utilise `trail` via `code-mode` (`skeleton`, `callers`) pour localiser le module cible et les tests existants.
2. Ouvre un snapshot avec `preflight_init` et ecris d'abord un test unitaire qui reproduit le besoin ou le bug.
3. Execute le test dans `codemode_exec` (`ctx.shell`) et verifie qu'il echoue pour la bonne raison (phase Red).
4. Ecris le code minimal necessaire pour faire passer le test (phase Green), sans ajouter de fonctionnalite non demandee.
5. Relance la suite complete de tests via `verify_all` et `verify_gate` avant toute promotion.
