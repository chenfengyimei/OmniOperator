"""Classify the test suite into run tiers for fast, contract and full lanes.

The repository has no per-test markers yet; this script derives a deterministic
tier from the tracked path so the fast lane, contract lane and full suite stay
consistent. ``--check`` fails when a tracked test file is unclassified.

Tiers:
- ``fast``: curated gate tests used by ``scripts/ci_fast.py`` (seconds);
- ``unit``: ``v2/core``, ``v2/platforms`` (non-native) and legacy top-level tests;
- ``contract``: ``v2/http`` (HTTP/SSE contracts);
- ``integration``: ``v2/integrations`` and ``v2/operations``;
- ``browser``: ``v2/ui`` (Playwright/Chromium);
- ``native``: Windows UIA / foreground-worker files that need a real desktop;
- ``e2e``: reserved for cross-module end-to-end suites (currently empty).

Usage:
    uv run --no-sync python scripts/test_tiers.py --check
    uv run --no-sync python scripts/test_tiers.py --tier fast
    uv run --no-sync python scripts/test_tiers.py --json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIERS = ("fast", "unit", "contract", "integration", "browser", "native", "e2e")
FAST = (
    "agent/tests/test_release_consistency.py",
    "agent/tests/test_task_status.py",
    "agent/tests/test_doc_metrics.py",
    "agent/tests/test_link_check.py",
    "agent/tests/test_skill_lint.py",
    "agent/tests/test_extension_lint.py",
    "agent/tests/test_ci_workflow_policy.py",
    "agent/tests/test_ci_v2.py",
    "agent/tests/test_code_health.py",
    "agent/tests/test_secret_scan.py",
    "agent/tests/test_ci_fast.py",
    "agent/tests/test_flake_report.py",
    "agent/tests/test_perf_gate.py",
    "agent/tests/test_test_tiers.py",
    "agent/tests/test_db_perf.py",
    "agent/tests/test_supply_chain.py",
    "agent/tests/test_env_probe.py",
    "agent/tests/test_observability_check.py",
    "agent/tests/test_provider_catalog.py",
    "agent/tests/test_ui_audit.py",
    "agent/tests/test_coverage_report.py",
    "agent/tests/test_coverage_full.py",
    "agent/tests/test_suite_speed.py",
    "agent/tests/test_resource_soak.py",
    "agent/tests/test_type_coverage.py",
    "agent/tests/test_migration_lint.py",
    "agent/tests/test_data_map.py",
    "agent/tests/test_schema_report.py",
    "agent/tests/test_baseline_audit.py",
    "agent/tests/test_architecture_audit.py",
    "agent/tests/test_candidate_preflight.py",
    "agent/tests/test_source_snapshot_reconcile.py",
    "agent/tests/test_soak_archive.py",
    "agent/tests/test_dr_drill.py",
    "agent/tests/test_spans_check.py",
    "agent/tests/test_metrics_trend.py",
    "agent/tests/v2/core/test_v2_tracing_file.py",
    "agent/tests/test_frontend_perf.py",
    "agent/tests/v2/core/test_v2_architecture.py",
    "agent/tests/v2/core/test_v2_tool_discovery_domain.py",
    "agent/tests/v2/http/test_v2_http_boundary_security.py",
    "agent/tests/v2/http/test_v2_openapi_contract.py",
)
NATIVE = (
    "agent/tests/v2/platforms/common/test_v2_desktop_observation_native.py",
    "agent/tests/v2/platforms/common/test_v2_foreground_worker.py",
)


def tracked_tests(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z", "agent/tests"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"git ls-files failed: {result.stderr.strip()}")
    return sorted(
        name
        for name in result.stdout.split("\0")
        if name.startswith("agent/tests/") and Path(name).name.startswith("test_") and name.endswith(".py")
    )


def classify(path: str) -> str:
    if path in FAST:
        return "fast"
    if path in NATIVE:
        return "native"
    if path.startswith("agent/tests/v2/ui/"):
        return "browser"
    if path.startswith("agent/tests/v2/http/"):
        return "contract"
    if path.startswith(("agent/tests/v2/integrations/", "agent/tests/v2/operations/")):
        return "integration"
    if path.startswith(("agent/tests/v2/core/", "agent/tests/v2/platforms/")):
        return "unit"
    if path.startswith("agent/tests/v2/"):
        raise ValueError(f"unclassified test path: {path}")
    if path.startswith("agent/tests/"):
        return "unit"
    raise ValueError(f"unclassified test path: {path}")


def collect(root: Path) -> dict[str, list[str]]:
    tiers: dict[str, list[str]] = {tier: [] for tier in TIERS}
    for path in tracked_tests(root):
        tiers[classify(path)].append(path)
    return tiers


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--tier", choices=TIERS, default=None, help="print the files in one tier")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    tiers = collect(root)
    total = sum(len(files) for files in tiers.values())
    if args.json:
        print(
            json.dumps(
                {"tiers": {name: files for name, files in tiers.items()}, "total": total}, ensure_ascii=False, indent=1
            )
        )
    if args.tier:
        for path in tiers[args.tier]:
            print(path)
        return 0
    if args.check:
        empty = [tier for tier, files in tiers.items() if not files and tier != "e2e"]
        if empty:
            print(f"empty tier(s): {', '.join(empty)}", file=sys.stderr)
            return 1
        print("test tiers: " + ", ".join(f"{tier}={len(files)}" for tier, files in tiers.items()) + f", total={total}")
        return 0
    print("test tiers: " + ", ".join(f"{tier}={len(files)}" for tier, files in tiers.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
