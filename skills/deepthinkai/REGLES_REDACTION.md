# Règles strictes de rédaction et anti-traces IA

Tout texte généré (documentation, rapport, interface web, texte de maquette Figma) doit respecter ces règles :
1. Aucun tiret cadratin (—) ni demi-cadratin (–) : utiliser uniquement le tiret simple (-) ou reformuler la phrase.
2. Aucun guillemet courbe (‘ ’ “ ” « ») ni espace insécable : utiliser uniquement les guillemets droits (' et ") et des espaces ordinaires.
3. Aucun émoji ni pictogramme décoratif dans les textes, titres ou composants UI.
4. Éviter les listes à puces répétitives avec amorces en gras du type "- **Mot-clé :** explication" : privilégier des paragraphes fluides, directs et naturels.
5. Toujours passer les textes destinés à une maquette Figma ou un document dans `ctx.clean_text(texte)` avant livraison.
