---
name: archify
description: Generation de diagrammes d'architecture interactifs en HTML autonome pour explorer les composants, flux API, schemas SQL et montages materiels.
---

# Archify : Schema d'architecture interactif

Lorsque l'utilisateur demande un diagramme d'architecture, un schema de flux ou une vue visuelle du systeme :

1. Cartographie d'abord les composants reels du projet avec `trail` (`map`, `skeleton`, `callers`) et lis les fichiers de configuration (routes API, schema SQL, brochage firmware).
2. Genere une page HTML autonome unique (CSS et JavaScript integres, aucune dependance externe requise hors ligne) dans `docs/architecture-interactive.html` (ou le chemin demande).
3. Integre des blocs cliquables par couche (Client, API, Base de donnees, Materiel/Capteurs), des fleches de flux orientees, un filtre par module et un panneau lateral affichant les fichiers sources, ports et endpoints exacts de chaque noeud.
4. Passe tous les libelles de la page dans `ctx.clean_text()` selon `REGLES_REDACTION.md` et valide le fichier avec `verify_all`.
