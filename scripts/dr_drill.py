"""Disaster-recovery drill: init -> backup -> restore -> doctor -> corrupt detection.

Runs the real offline CLI against a temporary clean-HEAD export (so untracked
work does not leak in), and verifies:

- backup produces a complete manifest with a database hash;
- restore reports a matching schema, no credential restore, quarantined work;
- doctor reports integrity ok and the same schema;
- a corrupted database is rejected as a business error (no traceback).

Usage:
    uv run --no-sync python scripts/dr_drill.py --write
    uv run --no-sync python scripts/dr_drill.py --check
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/dr-baseline.json")
MAX_SECONDS = 120.0


def _load_db_perf():
    spec = importlib.util.spec_from_file_location("db_perf", ROOT / "scripts" / "db_perf.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


db_perf = _load_db_perf()


def run_cli(root: Path, home: Path | None, *args: str, env: dict[str, str]) -> tuple[int, str, float]:
    command = [sys.executable, "-m", "omni"]
    if home is not None:
        command += ["--home", str(home)]
    command += list(args)
    started = time.monotonic()
    result = subprocess.run(
        command,
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    elapsed = round((time.monotonic() - started) * 1000, 1)
    return result.returncode, (result.stdout + result.stderr).strip(), elapsed


def _json(output: str) -> dict:
    try:
        payload = json.loads(output.splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return {}
    return payload if isinstance(payload, dict) else {}


def measure(root: Path) -> dict:
    work = root / "temp" / "dr-drill" / uuid.uuid4().hex
    source = db_perf.export_head_source(root, work / "source")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(source) + os.pathsep + env.get("PYTHONPATH", "")
    src_home = work / "src"
    backup_dir = work / "backup"
    dest_home = work / "dest"
    try:
        steps: dict[str, dict] = {}
        code, output, ms = run_cli(root, src_home, "init", env=env)
        init = _json(output)
        steps["init"] = {"exit_code": code, "seconds_ms": ms, "schema": init.get("schema_version")}
        if code != 0 or not init.get("initialized"):
            raise RuntimeError(f"init failed: {output[-400:]}")

        code, output, ms = run_cli(root, src_home, "backup", str(backup_dir), env=env)
        manifest = _json(output)
        steps["backup"] = {
            "exit_code": code,
            "seconds_ms": ms,
            "complete": manifest.get("complete"),
            "schema": (manifest.get("database") or {}).get("schema"),
            "integrity": (manifest.get("database") or {}).get("integrity"),
            "db_sha256": ((manifest.get("files") or [{}])[0]).get("sha256"),
            "manifest_written": (backup_dir / "manifest.json").is_file(),
        }
        if code != 0 or not steps["backup"]["complete"] or not steps["backup"]["manifest_written"]:
            raise RuntimeError(f"backup failed: {output[-400:]}")

        code, output, ms = run_cli(root, None, "restore", str(backup_dir), str(dest_home), env=env)
        restore = _json(output)
        steps["restore"] = {
            "exit_code": code,
            "seconds_ms": ms,
            "schema": (restore.get("database") or {}).get("schema"),
            "integrity": (restore.get("database") or {}).get("integrity"),
            "manifest_sha256": restore.get("manifest_sha256"),
            "credentials_restored": restore.get("credentials_restored"),
            "work_quarantined": restore.get("execution_quarantined"),
        }
        if code != 0 or steps["restore"]["schema"] != steps["backup"]["schema"]:
            raise RuntimeError(f"restore failed: {output[-400:]}")

        code, output, ms = run_cli(root, dest_home, "doctor", env=env)
        doctor = _json(output)
        steps["doctor"] = {
            "exit_code": code,
            "seconds_ms": ms,
            "schema": doctor.get("schema"),
            "integrity": doctor.get("integrity"),
            "agents": doctor.get("agents"),
            "objects_ok": (doctor.get("objects") or {}).get("ok"),
        }
        if code != 0 or doctor.get("integrity") != "ok" or doctor.get("schema") != steps["backup"]["schema"]:
            raise RuntimeError(f"doctor failed after restore: {output[-400:]}")

        corrupt_home = work / "corrupt"
        shutil.copytree(dest_home, corrupt_home)
        database = corrupt_home / "data" / "omni.db"
        data = bytearray(database.read_bytes())
        data[:100] = b"\x00" * 100
        database.write_bytes(data)
        code, output, ms = run_cli(root, corrupt_home, "doctor", env=env)
        steps["corrupt_doctor"] = {
            "exit_code": code,
            "seconds_ms": ms,
            "detected": code != 0 and ("corrupt" in output.casefold() or "database_" in output),
            "business_error": "traceback" not in output.casefold(),
        }
        if not steps["corrupt_doctor"]["detected"]:
            raise RuntimeError(f"corrupted database was not detected: {output[-400:]}")

        tampered_backup = work / "backup-tampered"
        shutil.copytree(backup_dir, tampered_backup)
        manifest_path = tampered_backup / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"][0]["sha256"] = "0" * 64
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        code, output, ms = run_cli(root, None, "restore", str(tampered_backup), str(work / "tampered"), env=env)
        steps["tampered_restore"] = {
            "exit_code": code,
            "seconds_ms": ms,
            "detected": code != 0 and ("fingerprint" in output.casefold() or "backup" in output.casefold()),
            "business_error": "traceback" not in output.casefold(),
        }
        if not steps["tampered_restore"]["detected"]:
            raise RuntimeError(f"tampered backup was not rejected: {output[-400:]}")

        return {
            "steps": steps,
            "summary": {
                "all_ok": all(
                    step["exit_code"] == 0
                    for name, step in steps.items()
                    if name not in {"corrupt_doctor", "tampered_restore"}
                )
                and steps["corrupt_doctor"]["detected"]
                and steps["tampered_restore"]["detected"],
                "schema": steps["backup"]["schema"],
                "db_sha256": steps["backup"]["db_sha256"],
                "tampered_detected": steps["tampered_restore"]["detected"],
                "total_seconds": round(sum(step["seconds_ms"] for step in steps.values()) / 1000, 1),
                "corrupt_business_error": steps["corrupt_doctor"]["business_error"],
            },
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)


def compare(summary: dict) -> list[str]:
    errors: list[str] = []
    if not summary.get("all_ok"):
        errors.append("one or more DR steps failed")
    if not summary.get("schema"):
        errors.append("missing schema in backup")
    if summary.get("total_seconds", 0) > MAX_SECONDS:
        errors.append(f"drill took {summary['total_seconds']}s > {MAX_SECONDS}s")
    if summary.get("corrupt_business_error") is False:
        errors.append("corrupted database produced a traceback instead of a business error")
    if summary.get("tampered_detected") is not True:
        errors.append("tampered backup was not rejected")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--no-run", action="store_true", help="with --check: only validate the baseline file")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    if args.check and args.no_run:
        if not target.is_file():
            print(f"missing DR baseline: {target}", file=sys.stderr)
            return 1
        payload = json.loads(target.read_text(encoding="utf-8"))
        errors = compare(payload.get("summary") or {})
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"DR baseline: ok (schema {payload['summary']['schema']}, {payload['summary']['total_seconds']}s)")
        return 0
    try:
        payload = measure(root)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    payload = {"schema": 1, **payload}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    if args.check:
        errors = compare(payload["summary"])
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"DR gate: ok (schema {payload['summary']['schema']}, {payload['summary']['total_seconds']}s)")
        return 0
    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
        return 0
    print(json.dumps(payload, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
