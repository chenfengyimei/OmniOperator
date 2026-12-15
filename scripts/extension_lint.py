"""Lint extension examples without executing their code.

Reads each ``extension.json``, validates it through the runtime manifest parser,
checks the declared entry file exists and compiles, requires an ``invoke``
callable, and enforces the static package size limits.

Usage:
    uv run --no-sync python scripts/extension_lint.py --check
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIR = ROOT / "agent" / "examples" / "extensions"


def lint_dir(directory: Path) -> dict:
    from omni.domain.contracts import BusinessError
    from omni.domain.extensions import (
        MAX_FILE_BYTES,
        MAX_FILES,
        MAX_MANIFEST_BYTES,
        MAX_PACKAGE_BYTES,
        parse_manifest,
    )

    errors: list[str] = []
    extensions: list[dict] = []
    for manifest_path in sorted(directory.glob("*/extension.json")):
        relative = manifest_path.relative_to(directory).as_posix()
        raw = manifest_path.read_bytes()
        if len(raw) > MAX_MANIFEST_BYTES:
            errors.append(f"{relative}: manifest exceeds {MAX_MANIFEST_BYTES} bytes")
            continue
        try:
            data = json.loads(raw.decode("utf-8"))
            manifest = parse_manifest(data)
        except (BusinessError, ValueError, TypeError, UnicodeError) as exc:
            errors.append(f"{relative}: invalid manifest: {exc}")
            continue
        entry_name = str(manifest["entry"])
        entry = manifest_path.parent / entry_name
        if not entry.is_file():
            errors.append(f"{relative}: entry {entry_name!r} is missing")
            continue
        try:
            source = entry.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(entry))
            compile(source, str(entry), "exec")
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            errors.append(f"{relative}: entry does not parse: {exc}")
            continue
        if not any(isinstance(node, ast.FunctionDef) and node.name == "invoke" for node in tree.body):
            errors.append(f"{relative}: entry must define a top-level invoke(name, arguments, context)")
        files = [path for path in manifest_path.parent.rglob("*") if path.is_file()]
        if len(files) > MAX_FILES:
            errors.append(f"{relative}: {len(files)} files exceed {MAX_FILES}")
        if any(path.stat().st_size > MAX_FILE_BYTES for path in files):
            errors.append(f"{relative}: a file exceeds {MAX_FILE_BYTES} bytes")
        if sum(path.stat().st_size for path in files) > MAX_PACKAGE_BYTES:
            errors.append(f"{relative}: package exceeds {MAX_PACKAGE_BYTES} bytes")
        tools = manifest.get("tools") or []
        extensions.append(
            {
                "id": manifest["id"],
                "version": manifest["version"],
                "entry": entry_name,
                "tools": [str(tool["name"]) for tool in tools],
            }
        )
    if not extensions and not errors:
        errors.append(f"no extension.json found under {directory}")
    return {"count": len(extensions), "extensions": extensions, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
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
    if args.check:
        summary = ", ".join(
            f"{item['id']}@{item['version']}({'+'.join(item['tools'])})" for item in result["extensions"]
        )
        print(f"extensions: ok ({result['count']} examples: {summary})")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
