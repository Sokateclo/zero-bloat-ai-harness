---
name: office-pdf-docs
description: Generation et inspection de documents Word (.docx), PowerPoint (.pptx), Excel (.xlsx) et PDF conformes aux regles typographiques strictes (REGLES_REDACTION.md).
---

# Office & PDF Docs (.docx, .pptx, .xlsx, .pdf)

Utilise cette competence lorsque l'utilisateur demande un rapport Word, une presentation PowerPoint, un classeur Excel ou un document PDF.

## Regles obligatoires

1. **Conformite redactionnelle stricte** : passe tous les textes dans `ctx.clean_text()` (`deepthinkai`) ou `python3 ~/.agents/skills/office-pdf-docs/scripts/office_helper.py --clean-text <fichier>` avant d'ecrire le document (aucun tiret cadratin, aucun guillemet courbe, aucun emoji, aucune puce `- **Mot-cle :**`).
2. **Environnement Python isole (PEP 668)** : ne jamais installer de bibliotheque avec `pip install` global sur Ubuntu. Utilise l'environnement dedie du skill via :
   `python3 ~/.agents/skills/office-pdf-docs/scripts/office_helper.py --ensure-venv`
   puis execute tes scripts avec `~/.agents/skills/office-pdf-docs/.venv/bin/python`.
3. **Verification visuelle** : pour les PDF et presentations critiques, convertis en apercu ou controle le texte extrait avant livraison.
