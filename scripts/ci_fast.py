"""Fast local/CI lane: static gates, generated-file freshness and a core test subset.

Target: under ten minutes on a developer machine. It deliberately excludes the
browser/UIA/platform suites and the full offline run; those stay in the manual
full-validation workflow.

Usage:
    uv run --no-sync python scripts/ci_fast.py
    uv run --no-sync python scripts/ci_fast.py --json out.json
    uv run --no-sync python scripts/ci_fast.py --skip-pyright
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAST_TESTS = (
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


def build_steps(python: str, skip_pyright: bool = False) -> list[dict]:
    steps: list[dict] = [
        {
            "name": "release-consistency",
            "argv": [python, "scripts/check_release_consistency.py"],
        },
        {"name": "task-status", "argv": [python, "scripts/task_status.py", "--check"]},
        {"name": "doc-metrics", "argv": [python, "scripts/doc_metrics.py", "--check"]},
        {"name": "link-check", "argv": [python, "scripts/link_check.py", "--check"]},
        {"name": "skill-lint", "argv": [python, "scripts/skill_lint.py", "--check"]},
        {"name": "extension-lint", "argv": [python, "scripts/extension_lint.py", "--check"]},
        {"name": "code-health", "argv": [python, "scripts/code_health.py", "--check"]},
        {"name": "secret-scan", "argv": [python, "scripts/secret_scan.py", "--check"]},
        {
            "name": "coverage-baseline",
            "argv": [python, "scripts/coverage_full.py", "--check", "--no-run"],
        },
        {"name": "suite-speed", "argv": [python, "scripts/suite_speed.py", "--check"]},
        {"name": "resource-baseline", "argv": [python, "scripts/resource_soak.py", "--check", "--no-run"]},
        {"name": "type-coverage", "argv": [python, "scripts/type_coverage.py", "--check"]},
        {"name": "migration-lint", "argv": [python, "scripts/migration_lint.py", "--check"]},
        {"name": "schema-report", "argv": [python, "scripts/schema_report.py", "--check"]},
        {"name": "data-map", "argv": [python, "scripts/data_map.py", "--check"]},
        {"name": "dr-baseline", "argv": [python, "scripts/dr_drill.py", "--check", "--no-run"]},
        {"name": "spans-baseline", "argv": [python, "scripts/spans_check.py", "--check", "--no-run"]},
        {"name": "metrics-trend", "argv": [python, "scripts/metrics_trend.py", "--check", "--no-run"]},
        {"name": "project-index", "argv": [python, "scripts/project_index.py", "--check"]},
        {"name": "baseline-audit", "argv": [python, "scripts/baseline_audit.py", "--check"]},
        {"name": "architecture-audit", "argv": [python, "scripts/architecture_audit.py", "--check"]},
        {"name": "ruff-check", "argv": [python, "-m", "ruff", "check", "agent/src/omni"]},
        {
            "name": "ruff-format",
            "argv": [
                python,
                "-m",
                "ruff",
                "format",
                "--check",
                "agent/src/omni",
                "agent/tests",
                "agent/scripts",
                "agent/hatch_build.py",
            ],
        },
    ]
    if not skip_pyright:
        steps.append(
            {
                "name": "pyright-strict",
                "argv": [python, "-m", "pyright", "--project", "pyrightconfig.strict.json"],
            }
        )
    steps.append({"name": "fast-tests", "argv": [python, "-m", "pytest", "-q", "-n", "0", *FAST_TESTS]})
    return steps


def run_steps(root: Path, steps: list[dict], runner=subprocess.run) -> dict:
    results = []
    for step in steps:
        started = time.monotonic()
        print(f"[fast-lane] {step['name']}: {' '.join(step['argv'])}", flush=True)
        try:
            completed = runner(step["argv"], cwd=root, check=False)
            code = completed.returncode
        except OSError as exc:
            print(f"[fast-lane] {step['name']} could not start: {exc}", file=sys.stderr)
            code = 127
        elapsed = round(time.monotonic() - started, 2)
        results.append({"name": step["name"], "argv": step["argv"], "returncode": code, "seconds": elapsed})
        if code != 0:
            print(f"[fast-lane] FAILED {step['name']} (exit={code}, {elapsed}s)", file=sys.stderr)
            return {"ok": False, "failed": step["name"], "steps": results}
    return {"ok": True, "failed": None, "steps": results}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--skip-pyright", action="store_true")
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    steps = build_steps(args.python, args.skip_pyright)
    started = time.monotonic()
    report = run_steps(root, steps)
    report["seconds"] = round(time.monotonic() - started, 2)
    if args.json is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    if report["ok"]:
        print(f"[fast-lane] ok ({report['seconds']}s)")
        return 0
    print(f"[fast-lane] failed at {report['failed']} ({report['seconds']}s)", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
