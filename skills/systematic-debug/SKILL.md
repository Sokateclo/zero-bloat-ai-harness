---
name: systematic-debug
description: Diagnostic methodique d'un bug materiel, reseau ou logiciel par hypothese verifiable avant tout correctif.
---

# Debogage systematique

Interdiction de modifier le code a l'aveugle tant que la cause racine n'est pas prouvee.

1. Collecte les faits bruts : message d'erreur exact, logs compresses, ports ouverts (`preflight_triage`), dernier commit fonctionnel (`git log`).
2. Cartographie les appelants et dependances du composant fautif avec `trail` (`callers`, `ask`) ou inspecte le binaire avec `rea`.
3. Formule une hypothese unique et teste-la en lecture seule (requete HTTP, commande de diagnostic, inspection d'etat) dans `codemode_exec`.
4. Applique le correctif minimal une fois la cause confirmee, verifie la non-regression avec `verify_all` et `verify_gate`, puis consigne la lecon via `save_lesson`.
