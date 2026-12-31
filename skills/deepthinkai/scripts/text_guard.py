import re
from typing import Any, Dict, List

EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E0-\U0001F1FF]"
)

def clean_text(text: str) -> str:
    """Normalise la typographie et supprime les marqueurs IA courants."""
    replacements = {
        "\u2014": "-",   # tiret cadratin
        "\u2013": "-",   # tiret demi-cadratin
        "\u2018": "'",   # apostrophe courbe gauche
        "\u2019": "'",   # apostrophe courbe droite
        "\u201c": '"',   # guillemet courbe gauche
        "\u201d": '"',   # guillemet courbe droite
        "\u00ab": '"',   # guillemet chevron gauche
        "\u00bb": '"',   # guillemet chevron droit
        "\u00a0": " ",   # espace insécable
        "\u202f": " ",   # espace fine insécable
        "\u2026": "...", # points de suspension typographiques
    }
    out = text
    for bad, good in replacements.items():
        out = out.replace(bad, good)
    out = EMOJI_RE.sub("", out)
    # Nettoie les doubles espaces créés après suppression d'émojis
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out

def audit_text_traces(text: str) -> Dict[str, Any]:
    """Détecte les tics typographiques et structurels d'une génération IA brute."""
    issues: List[str] = []
    if "\u2014" in text or "\u2013" in text:
        issues.append("Tiret cadratin ou demi-cadratin détecté (remplacer par -)")
    if any(ch in text for ch in ("\u2018", "\u2019", "\u201c", "\u201d", "\u00ab", "\u00bb")):
        issues.append("Guillemets ou apostrophes courbes détectés (utiliser ' ou \")")
    if "\u00a0" in text or "\u202f" in text:
        issues.append("Espace insécable détecté")
    if EMOJI_RE.search(text):
        issues.append("Émoji détecté dans le texte")
    bold_bullets = re.findall(r"(?m)^\s*[-*]\s+\*\*[^*]+:\*\*", text)
    if len(bold_bullets) >= 3:
        issues.append(f"Structure répétitive de {len(bold_bullets)} puces avec amorce en gras détectée")
    return {
        "clean": len(issues) == 0,
        "issues": issues,
    }
