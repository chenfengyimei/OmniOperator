"""Offline secret-pattern scan for shipped code and configuration.

Scans tracked code/config directories (not tests or docs) for high-signal secret
shapes: private keys, cloud/API tokens and Bilibili session cookies. Findings
never print the full secret; only the first characters plus an ellipsis.

History-wide scanning with known literals stays in ``scripts/audit_sensitive.py``.

Usage:
    uv run --no-sync python scripts/secret_scan.py --check
    uv run --no-sync python scripts/secret_scan.py --write
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/secret-scan.json")
SCAN_PREFIXES = (
    "agent/src/",
    "agent/scripts/",
    "scripts/",
    "WorkWeb/ui/",
    "web/ui/",
    "config/",
    "deploy/",
)
RULES: dict[str, re.Pattern[str]] = {
    "private-key": re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----"),
    "aws-access-key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "openai-style-key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    "github-token": re.compile(r"\b(?:ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"),
    "slack-token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    "google-api-key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "bilibili-sessdata": re.compile(r"\bSESSDATA=[^;\"'\s]{10,}"),
    "bilibili-csrf": re.compile(r"\bbili_jct=[0-9a-f]{20,}"),
}
PLACEHOLDER_MARKERS = ("example", "your-", "your_", "canary", "redacted", "placeholder", "dummy", "xxxx", "<", "...")
ALLOWLIST: dict[str, str] = {
    # Synthetic key used to prove credential redaction in a manual acceptance script;
    # it is never sent to a provider.
    "agent/scripts/manual_d36_acceptance.py": "synthetic redaction canary in a manual acceptance script",
}


def tracked_files(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"git ls-files failed: {result.stderr.strip()}")
    return [
        name for name in result.stdout.split("\0") if name and any(name.startswith(prefix) for prefix in SCAN_PREFIXES)
    ]


def preview(secret: str) -> str:
    head = secret[:6]
    return head + "…"


def scan_text(text: str) -> list[dict]:
    findings: list[dict] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        lowered = line.casefold()
        if any(marker in lowered for marker in PLACEHOLDER_MARKERS):
            continue
        for rule, pattern in RULES.items():
            for match in pattern.finditer(line):
                findings.append({"rule": rule, "line": line_number, "preview": preview(match.group(0))})
    return findings


def scan(root: Path) -> dict:
    findings: list[dict] = []
    files: list[str] = []
    allowed: dict[str, str] = {}
    for name in tracked_files(root):
        path = root / name
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        files.append(name)
        if name in ALLOWLIST:
            allowed[name] = ALLOWLIST[name]
            continue
        for finding in scan_text(text):
            findings.append({"file": name, **finding})
    return {
        "schema": 1,
        "files_scanned": len(files),
        "rules": sorted(RULES),
        "allowlist": allowed,
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    report = scan(root)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    if args.check:
        errors: list[str] = []
        if report["findings"]:
            errors.extend(
                f"{finding['file']}:{finding['line']} {finding['rule']} ({finding['preview']})"
                for finding in report["findings"]
            )
        if not target.is_file():
            errors.append(f"missing secret-scan baseline: {target}")
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"secret scan: ok ({report['files_scanned']} files, 0 findings, {len(RULES)} rules)")
        return 0
    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
        return 0
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
