"""Smoke test for TS / C / C++ processors. Run from repo root:
    uv run python tests/smoke_cstyle.py
"""
import importlib
from types import SimpleNamespace
from tree_sitter import Language, Parser
from newnat.transform import LANG_TO_PROCESSOR
from newnat.utils import LANGUAGE_CONFIG

SAMPLES = {
"c": b"""int f(int a, int b) {
    int r = 0;
    if (a < b) {
        r = a;
    } else {
        r = b;
    }
    if (a >= 10) { r += 1; }
    for (int i = 0; i < b; i += 2) {
        r += i * 2;
    }
    while (r > 100) { r--; }
    return r;
}
""",
"cpp": b"""int f(int a, int b) {
    int r = 0;
    if (a < b) {
        r = a;
    } else {
        r = b;
    }
    if (a == b) { r += 1; }
    for (int i = 0; i < b; i += 2) {
        r += i * 2;
    }
    while (r > 100) { r--; }
    return r;
}
""",
"typescript": b"""function f(a: number, b: number): number {
    let r = 0;
    if (a < b) {
        r = a;
    } else {
        r = b;
    }
    if (a === b) { r += 1; }
    for (let i = 0; i < b; i += 2) {
        r += i * 2;
    }
    while (r > 100) { r--; }
    return r;
}
""",
}

for lang, src in SAMPLES.items():
    cfg = LANGUAGE_CONFIG[lang]
    mod = importlib.import_module(cfg["module"])
    parser = Parser(Language(getattr(mod, cfg["factory"])()))
    tree = parser.parse(src)
    fn_node = next(n for n in tree.root_node.children if n.type in cfg["functions"])
    for name in ["block_swap", "operand_swap", "insert_dead_code", "var_renaming",
                 "for_while_swap", "compound_assign_expand", "redundant_paren"]:
        fn = SimpleNamespace(root_node=fn_node,
                             source=src[fn_node.start_byte:fn_node.end_byte].decode(),
                             start_byte=fn_node.start_byte, end_byte=fn_node.end_byte)
        proc = LANG_TO_PROCESSOR[lang]()
        try:
            out, code, ok = getattr(proc, name)(fn, src)
        except Exception as e:
            print(f"[{lang}] {name}: EXC {type(e).__name__}: {e}")
            continue
        bad = parser.parse(out).root_node.has_error
        print(f"[{lang}] {name}: changed={ok} parse_error={bad}")
        if ok:
            print("   ", code.strip().replace("\n", "\n    "))

print("\nReminder: every line with changed=True must show parse_error=False.")