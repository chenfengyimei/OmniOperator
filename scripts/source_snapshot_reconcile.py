"""Compare a frozen candidate source snapshot with a clean-worktree snapshot.

Classifies every differing file against the worktree's bytes as an EOL-only
transform (LF/CRLF normalization) or a semantic difference. Used before desktop
replay/release evidence to make line-ending drift explicit without silently
accepting content changes.

Usage:
    uv run --no-sync python scripts/source_snapshot_reconcile.py \
        --expected temp/release/v1.1.0/source.json \
        --actual D:/xm/omni-soak/verify/candidate-snapshot.json \
        --worktree D:/xm/omni-110-candidate
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def transform_variants(data: bytes) -> dict[str, bytes]:
    lf = data.replace(b"\r\n", b"\n")
    return {"raw": data, "lf": lf, "crlf": lf.replace(b"\n", b"\r\n")}


def reconcile(expected: dict, actual: dict, worktree: Path) -> dict:
    old = expected.get("files") or {}
    new = actual.get("files") or {}
    keys = sorted(set(old) | set(new))
    diff = [name for name in keys if old.get(name) != new.get(name)]
    missing = sorted(set(old) - set(new))
    extra = sorted(set(new) - set(old))
    only_eol: list[dict] = []
    semantic: list[dict] = []
    for name in diff:
        if name in missing or name in extra:
            semantic.append({"file": name, "reason": "missing_or_extra"})
            continue
        path = worktree / name
        if not path.is_file():
            semantic.append({"file": name, "reason": "worktree_file_missing"})
            continue
        variants = transform_variants(path.read_bytes())
        matched = next(
            (kind for kind, value in variants.items() if hashlib.sha256(value).hexdigest() == old[name]), None
        )
        if matched is None:
            semantic.append({"file": name, "reason": "hash_differs_non_eol"})
        else:
            only_eol.append({"file": name, "expected_matches": matched})
    ok = not semantic and not missing and not extra
    return {
        "ok": ok,
        "expected_sha256": expected.get("source_sha256"),
        "actual_sha256": actual.get("source_sha256"),
        "files_expected": len(old),
        "files_actual": len(new),
        "different_files": len(diff),
        "missing_files": missing[:20],
        "extra_files": extra[:20],
        "eol_only_count": len(only_eol),
        "semantic_count": len(semantic),
        "eol_only": only_eol[:20],
        "semantic": semantic[:20],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected", type=Path, required=True)
    parser.add_argument("--actual", type=Path, required=True)
    parser.add_argument("--worktree", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    expected = json.loads(args.expected.read_text(encoding="utf-8"))
    actual = json.loads(args.actual.read_text(encoding="utf-8"))
    result = reconcile(expected, actual, args.worktree.resolve())
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    if result["ok"]:
        print(
            f"source snapshots: {'identical' if result['different_files'] == 0 else 'EOL-only differences'} "
            f"({result['files_expected']} files, {result['eol_only_count']} EOL-only, {result['semantic_count']} semantic)"
        )
        return 0
    print(
        f"source snapshots: semantic differences ({result['semantic_count']} semantic, "
        f"{result['eol_only_count']} EOL-only, missing={len(result['missing_files'])}, extra={len(result['extra_files'])})",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
