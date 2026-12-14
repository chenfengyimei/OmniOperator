"""Supply-chain SBOM and lock-consistency tests (offline)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "supply_chain.py"

LOCK_FIXTURE = """
version = 1
revision = 5

[[package]]
name = "demo_pkg"
version = "1.2.3"
sdist = { url = "https://example.invalid/demo_pkg-1.2.3.tar.gz", hash = "sha256:aa", size = 10 }

[[package]]
name = "other-pkg"
version = "0.1.0"
wheels = [
    { url = "https://example.invalid/other_pkg-0.1.0-py3-none-any.whl", hash = "sha256:bb", size = 20 },
]

[[package]]
name = "omnioperator"
version = "1.1.0"
"""


def _load_module():
    spec = importlib.util.spec_from_file_location("supply_chain", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["supply_chain"] = module
    spec.loader.exec_module(module)
    return module


supply_chain = _load_module()


def test_load_lock_normalizes_names_and_collects_hashes(tmp_path: Path) -> None:
    lock_path = tmp_path / "uv.lock"
    lock_path.write_text(LOCK_FIXTURE, encoding="utf-8")
    lock = supply_chain.load_lock(lock_path)
    packages = lock["packages"]
    assert packages["demo-pkg"]["version"] == "1.2.3"
    assert packages["demo-pkg"]["hashes"] == ["sha256:aa"]
    assert packages["other-pkg"]["hashes"] == ["sha256:bb"]
    assert len(lock["sha256"]) == 64


def test_compare_installed_reports_drift() -> None:
    locked = {
        "a": {"version": "1.0.0", "hashes": []},
        "b": {"version": "2.0.0", "hashes": []},
    }
    report = supply_chain.compare_installed({"a": "1.0.0", "b": "2.1.0", "c": "3.0.0"}, locked)
    assert report["checked"] == 3
    assert report["missing_from_lock"] == ["c"]
    assert report["version_mismatch"] == [{"name": "b", "installed": "2.1.0", "locked": "2.0.0"}]
    assert report["lock_only"] == []


def test_sbom_has_purls_and_hashes() -> None:
    packages = {
        "demo-pkg": {"version": "1.2.3", "hashes": ["sha256:aa"]},
        "other-pkg": {"version": "0.1.0", "hashes": ["sha256:bb", "sha256:cc"]},
    }
    payload = supply_chain.sbom(packages, "1.1.0")
    assert payload["bomFormat"] == "CycloneDX"
    assert payload["metadata"]["component"]["version"] == "1.1.0"
    components = {item["name"]: item for item in payload["components"]}
    assert components["demo-pkg"]["purl"] == "pkg:pypi/demo-pkg@1.2.3"
    assert components["demo-pkg"]["hashes"] == [{"alg": "SHA-256", "content": "aa"}]
    assert "hashes" not in components["other-pkg"]


def test_current_repository_supply_chain_is_consistent() -> None:
    report = supply_chain.build_report(REPO)
    assert report["missing_from_lock"] == []
    assert report["version_mismatch"] == []
    assert report["project_version"]
    assert report["sbom_components"] > 100
    baseline = REPO / "docs/v/index/supply-chain.json"
    assert baseline.is_file(), "supply-chain baseline missing"
    stored = json.loads(baseline.read_text(encoding="utf-8"))
    assert stored["lock"]["sha256"] == report["lock"]["sha256"]
