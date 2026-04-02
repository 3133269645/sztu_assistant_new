# =============================================================================
# python -m skill.run_skill_constructor
# =============================================================================

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from General_functions.utils import get_project_root


def main() -> None:
    root = Path(get_project_root())
    ap = argparse.ArgumentParser(
        description="Skill build pipeline: product → dev ↔ test → code audit → product report"
    )
    ap.add_argument("--text", "-t", type=str, default="", help="Requirement text")
    ap.add_argument("--file", "-f", action="append", default=[], help="Requirement file (repeatable)")
    ap.add_argument("--dir", "-d", action="append", default=[], help="Requirement folder")
    ap.add_argument("--max-iter", type=int, default=4, help="Max dev-test rounds")
    args = ap.parse_args()

    paths = []
    for f in args.file:
        paths.append(root / f)
    for d in args.dir:
        paths.append(root / d)

    req = None
    if paths:
        req = paths if len(paths) > 1 else paths[0]

    from skill.run_skill_constructor.runner import run_skill_constructor

    out = run_skill_constructor(
        requirement=req,
        requirement_text=args.text or None,
        max_dev_test_iterations=args.max_iter,
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0 if out.get("success") else 1)


if __name__ == "__main__":
    main()
