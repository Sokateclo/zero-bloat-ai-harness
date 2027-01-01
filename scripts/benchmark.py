#!/usr/bin/env python3
import ast
import re
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def rtk_compress(raw: str) -> str:
    text = re.sub(r"\x1b\[[0-9;]*[mGKHF]", "", raw)
    lines = [line.split("\r")[-1].rstrip() for line in text.splitlines() if line.strip()]
    compressed = []
    prev_norm = None
    repeat_count = 0
    for line in lines:
        norm = re.sub(r"\b\d+(?:\.\d+)?(?:ms|s|%|KB|MB)?\b", "#", line)
        if norm == prev_norm:
            repeat_count += 1
        else:
            if repeat_count > 0:
                compressed[-1] = f"{compressed[-1]} (x{repeat_count + 1})"
            compressed.append(line)
            prev_norm = norm
            repeat_count = 0
    if repeat_count > 0 and compressed:
        compressed[-1] = f"{compressed[-1]} (x{repeat_count + 1})"
    return "\n".join(compressed)


def extract_python_skeleton(src: str) -> str:
    tree = ast.parse(src)
    out = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            args = [a.arg for a in node.args.args]
            out.append(f"def {node.name}({', '.join(args)})")
        elif isinstance(node, ast.ClassDef):
            methods = [n.name for n in node.body if isinstance(n, ast.FunctionDef)]
            out.append(f"class {node.name}: {', '.join(methods)}")
    return "\n".join(out)


def main():
    py_files = [
        p for p in REPO_ROOT.rglob("*.py")
        if not any(part in {".git", ".venv", "__pycache__", "graft"} for part in p.parts)
    ]

    t0 = time.perf_counter()
    raw_chars = 0
    skel_chars = 0
    for pf in py_files:
        content = pf.read_text(encoding="utf-8", errors="ignore")
        raw_chars += len(content)
        try:
            skel_chars += len(extract_python_skeleton(content))
        except SyntaxError:
            skel_chars += len(content)
    ast_ms = (time.perf_counter() - t0) * 1000

    # Simulation d'un log de build/test bruyant (120 lignes repetitives + codes ANSI)
    noisy_lines = ["\x1b[33mnpm warn deprecated inflight@1.0.6: memory leak\x1b[0m"] * 60
    noisy_lines += ["\x1b[32m[test] PASS unit/session_guard_test.py (14ms)\x1b[0m"] * 60
    noisy_log = "\n".join(noisy_lines)

    t1 = time.perf_counter()
    compact_log = rtk_compress(noisy_log)
    rtk_ms = (time.perf_counter() - t1) * 1000

    ast_saving = (1 - (skel_chars / max(raw_chars, 1))) * 100
    rtk_saving = (1 - (len(compact_log) / max(len(noisy_log), 1))) * 100

    print("=== Zero-Bloat AI Harness | Benchmark Reproductible ===")
    print(f"1. Cartographie AST ({len(py_files)} fichiers Python en {ast_ms:.2f} ms)")
    print(f"   - Lecture brute : {raw_chars:,} chars (~{raw_chars // 4:,} tokens)")
    print(f"   - Squelette AST : {skel_chars:,} chars (~{skel_chars // 4:,} tokens)")
    print(f"   - Reduction     : -{ast_saving:.1f} %")
    print(f"2. Compression des logs terminal RTK ({rtk_ms:.2f} ms)")
    print(f"   - Log brut      : {len(noisy_log):,} chars (120 lignes)")
    print(f"   - Log compresse : {len(compact_log):,} chars (2 lignes)")
    print(f"   - Reduction     : -{rtk_saving:.1f} %")


if __name__ == "__main__":
    main()
