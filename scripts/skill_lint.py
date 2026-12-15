"""Lint repository skills: frontmatter, name/dir match, description/body limits, sections.

Checks every ``<dir>/SKILL.md`` under ``skills/`` (or ``--dir``). Uses the same
parser and limits as the runtime skill store so seed skills cannot drift.

Usage:
    uv run --no-sync python scripts/skill_lint.py --check
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def lint_dir(directory: Path) -> dict:
    from omni.memory.skills import MAX_DESCRIPTION, MIN_BODY, SECTIONS, parse_skill_md

    errors: list[str] = []
    names: list[str] = []
    files = sorted(directory.glob("*/SKILL.md"))
    for path in files:
        parsed = parse_skill_md(path)
        relative = path.relative_to(directory.parent).as_posix()
        if parsed is None:
            errors.append(f"{relative}: invalid frontmatter or format")
            continue
        meta = parsed["meta"]
        body = parsed["body"]
        name = str(meta.get("name") or "")
        description = str(meta.get("description") or "")
        if name != path.parent.name:
            errors.append(f"{relative}: name {name!r} does not match directory {path.parent.name!r}")
        if not description or len(description) > MAX_DESCRIPTION:
            errors.append(f"{relative}: description must be 1..{MAX_DESCRIPTION} characters")
        if len(body) < MIN_BODY:
            errors.append(f"{relative}: body shorter than {MIN_BODY} characters")
        missing = [section for section in SECTIONS if re.search(rf"(?m)^##\s+{re.escape(section)}\b", body) is None]
        if missing:
            errors.append(f"{relative}: missing sections {missing}")
        names.append(name or path.parent.name)
    if not files:
        errors.append(f"no SKILL.md found under {directory}")
    return {"files": len(files), "names": sorted(names), "errors": errors}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=ROOT / "skills")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    directory = args.dir.resolve()
    result = lint_dir(directory)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    if result["errors"]:
        for error in result["errors"]:
            print(f"error: {error}", file=sys.stderr)
        return 1
    if not args.check:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print(f"skills: ok ({result['files']} skills: {', '.join(result['names'])})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
