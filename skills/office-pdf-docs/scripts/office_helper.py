#!/usr/bin/env python3
import argparse
import importlib.util
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
VENV_DIR = SKILL_DIR / ".venv"
TEXT_GUARD_PATH = Path("/home/ted/Projets/skills/deepthinkai/scripts/text_guard.py")
PACKAGES = ["python-docx", "python-pptx", "openpyxl", "fpdf2", "pypdf"]

def clean_with_guard(text: str) -> str:
    if TEXT_GUARD_PATH.exists():
        spec = importlib.util.spec_from_file_location("text_guard", str(TEXT_GUARD_PATH))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if hasattr(mod, "clean_text"):
            return mod.clean_text(text)
    replacements = {
        "\u2014": "-",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00ab": '"',
        "\u00bb": '"',
        "\u00a0": " ",
        "\u202f": " ",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    return text

def ensure_venv():
    py_bin = VENV_DIR / "bin" / "python"
    if not py_bin.exists():
        print(f"Creation du venv isole : {VENV_DIR}")
        subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], check=True)
    print(f"Installation/verification de {', '.join(PACKAGES)} dans {VENV_DIR}...")
    subprocess.run([str(py_bin), "-m", "pip", "install", "-q", *PACKAGES], check=True)
    print(f"Pret : {py_bin}")

def main():
    parser = argparse.ArgumentParser(description="Utilitaire Office/PDF pour DeepThinkAI")
    parser.add_argument("--ensure-venv", action="store_true", help="Cree le .venv isole et installe python-docx, python-pptx, openpyxl, fpdf2, pypdf")
    parser.add_argument("--clean-text", default="", help="Nettoie un fichier texte selon REGLES_REDACTION.md")
    args = parser.parse_args()

    if args.ensure_venv:
        ensure_venv()
    if args.clean_text:
        p = Path(args.clean_text)
        cleaned = clean_with_guard(p.read_text(encoding="utf-8"))
        p.write_text(cleaned, encoding="utf-8")
        print(f"Texte nettoye : {p}")

if __name__ == "__main__":
    main()
