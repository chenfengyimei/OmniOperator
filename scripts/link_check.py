"""Check that relative Markdown links in docs/v and README resolve to tracked files.

Only local relative links are checked; http(s), mailto, tel, file and pure
anchors are skipped. Fenced code blocks are ignored. ``--check`` exits 1 on any
missing target so documentation drift is caught in the fast lane.

Usage:
    uv run --no-sync python scripts/link_check.py
    uv run --no-sync python scripts/link_check.py --check
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATHS = (Path("docs/v"), Path("README.md"))
LINK = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
FENCE = re.compile(r"```.*?```|~~~.*?~~~", re.DOTALL)
IGNORED_PREFIXES = ("#", "http://", "https://", "mailto:", "tel:", "file:", "data:")


def markdown_files(root: Path, targets: tuple[Path, ...]) -> list[Path]:
    files: list[Path] = []
    for target in targets:
        path = root / target
        if path.is_file() and path.suffix.lower() == ".md":
            files.append(path)
        elif path.is_dir():
            files.extend(sorted(path.rglob("*.md")))
    return sorted(set(files))


def links(text: str) -> list[str]:
    without_fences = FENCE.sub("", text)
    found: list[str] = []
    for match in LINK.finditer(without_fences):
        raw = match.group(1).strip()
        if not raw:
            continue
        if raw.startswith("<") and ">" in raw:
            raw = raw[1 : raw.index(">")]
        else:
            raw = raw.split()[0] if raw.split() else raw
        if raw and not raw.startswith(IGNORED_PREFIXES):
            found.append(raw)
    return found


def check(root: Path, targets: tuple[Path, ...] = DEFAULT_PATHS) -> dict:
    problems: list[str] = []
    count = 0
    files = markdown_files(root, targets)
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        for raw in links(text):
            relative = urllib.parse.unquote(raw.split("#", 1)[0])
            if not relative:
                continue
            count += 1
            resolved = (root / relative.lstrip("/")) if relative.startswith("/") else (path.parent / relative)
            if not resolved.resolve().exists():
                name = path.relative_to(root).as_posix()
                problems.append(f"{name}: {raw}")
    return {"files": len(files), "links": count, "problems": problems}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    result = check(root)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    if result["problems"]:
        for problem in result["problems"]:
            print(f"broken link: {problem}", file=sys.stderr)
        if args.check:
            return 1
    if args.check:
        print(f"links: ok ({result['files']} files, {result['links']} relative links)")
        return 0
    print(f"links checked: {result['files']} files, {result['links']} links, {len(result['problems'])} broken")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
