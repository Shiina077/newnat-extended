"""Stress test for insert_dead_code on C/C++ files.

Generates N randomly-seeded variants of a source file (all functions transformed,
exactly like the CLI) and writes them to an output folder so they can be
compiled, e.g. inside an ARVO container with `clang++ -fsyntax-only`.

    uv run python tests/stress_dead_code.py tests/dead_code_cases.cpp -n 30 -o out_dir
    uv run python tests/stress_dead_code.py file.cpp -n 30 -o out_dir --old   # HEAD implementation

It also runs static checks that do not need a compiler:
  * the transform introduces no new tree-sitter ERROR nodes;
  * no `case`/`default` label ends up inside an inserted dead block;
  * no `break`/`continue` is wrapped by a dead `if`.
"""
import argparse
import random
import subprocess
import sys
import tempfile
import types
from pathlib import Path

import numpy as np

from newnat.cli import load
from newnat.transform import main as run_transform, LANG_TO_PROCESSOR
from newnat.utils import get_parser, tree_walk

REPO = Path(__file__).resolve().parents[1]
DEAD_IF_CONDS = (b"if (0)", b"if (false)", b"if (1 < 0)")


def use_head_implementation() -> None:
    """Monkey-patch insert_dead_code with the version committed at git HEAD."""
    rel = "src/newnat/language_processors/CStyleProcessor.py"
    code = subprocess.check_output(["git", "show", f"HEAD:{rel}"], cwd=REPO, text=True)
    mod = types.ModuleType("CStyleProcessor_head")
    exec(compile(code, rel, "exec"), mod.__dict__)
    old = mod.CStyleProcessor.insert_dead_code
    for proc in LANG_TO_PROCESSOR.values():
        if "insert_dead_code" in {k for c in proc.__mro__ for k in c.__dict__} and \
                any(c.__name__ == "CStyleProcessor" for c in proc.__mro__):
            proc.insert_dead_code = old


def error_nodes(code: bytes, lang: str) -> int:
    tree = get_parser(lang).parse(code)
    return sum(1 for n in tree_walk(tree.root_node) if n.type == "ERROR" or n.is_missing)


def static_problems(out: bytes, src: bytes, lang: str) -> list[str]:
    problems = []
    tree = get_parser(lang).parse(out)
    # some real files already contain constructs tree-sitter cannot parse;
    # only errors *introduced* by the transform count
    if error_nodes(out, lang) > error_nodes(src, lang):
        problems.append("new parse error")
    for n in tree_walk(tree.root_node):
        if n.type != "if_statement":
            continue
        cond = out[n.start_byte:n.end_byte].split(b"{", 1)[0].strip()
        if not any(cond.startswith(c) for c in DEAD_IF_CONDS):
            continue
        for d in tree_walk(n):
            if d.type in ("case_statement",):
                problems.append(f"case label inside dead if @line {d.start_point[0] + 1}")
            if d.type in ("break_statement", "continue_statement"):
                # legal only if a loop/switch inside the dead block encloses it
                p, ok = d.parent, False
                while p is not None and p != n:
                    if p.type in ("for_statement", "while_statement", "do_statement",
                                  "for_range_loop", "switch_statement"):
                        ok = True
                        break
                    p = p.parent
                if not ok:
                    problems.append(f"{d.type} inside dead if @line {d.start_point[0] + 1}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("file", type=Path)
    ap.add_argument("-n", "--runs", type=int, default=20)
    ap.add_argument("-o", "--out", type=Path, required=True)
    ap.add_argument("--old", action="store_true", help="use the git HEAD implementation")
    args = ap.parse_args()

    if args.old:
        use_head_implementation()
    args.out.mkdir(parents=True, exist_ok=True)

    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for i in range(args.runs):
            random.seed(i)
            np.random.seed(i)
            funcs, lang, src = load(args.file, tmp / "raw", tmp / "meta.json")
            out, _, changed = run_transform(funcs, src, lang, "insert_dead_code")
            dst = args.out / f"v{i:03d}{args.file.suffix}"
            dst.write_bytes(out)
            probs = static_problems(out, src, lang)
            added = out.count(b"\n") - src.count(b"\n")
            status = "OK " if not probs else "BAD"
            bad += bool(probs)
            print(f"[{status}] seed={i:3d} changed={changed} +{added} lines {dst.name}"
                  + (f"  -> {'; '.join(probs[:3])}" if probs else ""))
    print(f"\nstatic check: {args.runs - bad}/{args.runs} variants clean")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
