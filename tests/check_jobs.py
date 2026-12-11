"""Parse every transformed file of a job. Usage: uv run python tests/check_jobs.py [jobs/<job-folder>]"""
import sys
from pathlib import Path
from newnat.utils import get_parser, EXT_TO_LANG, tree_walk

jobs = Path("jobs")
job = Path(sys.argv[1]) if len(sys.argv) > 1 else max(jobs.iterdir(), key=lambda p: p.stat().st_mtime)
COMPOUND = {"+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="}
ASSIGN = ("assignment_expression", "augmented_assignment_expression")

def count_compound(root, src):
    n = 0
    for node in tree_walk(root):
        if node.type in ASSIGN:
            op = node.child_by_field_name("operator")
            if op is not None and src[op.start_byte:op.end_byte].decode() in COMPOUND:
                n += 1
    return n

print("job:", job)
for f in sorted(job.rglob("*")):
    if f.suffix.lower() not in EXT_TO_LANG or "transformed" not in f.parts:
        continue
    src = f.read_bytes()
    tree = get_parser(EXT_TO_LANG[f.suffix.lower()]).parse(src)
    flag = "ERR" if tree.root_node.has_error else "ok "
    print(f"{flag} compound={count_compound(tree.root_node, src)}  {f.relative_to(job)}")