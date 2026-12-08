"""Smoke-test a prepared candidate tree in a child interpreter; no install, switch or migration."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from typing import cast

from omni.adapters.persistence.maintenance import durable_json
from omni.adapters.platform.releases.wheel_environment import installed_environment
from omni.adapters.platform.releases.wheel_prepare import FORMAT as PREPARED_FORMAT
from omni.adapters.platform.runtime.paths import InstancePaths
from omni.adapters.platform.runtime.permissions import private_path
from omni.adapters.platform.runtime.runtime_identity import read_private
from omni.adapters.workweb_assets import WORKWEB_PACKAGE_FILES
from omni.application.ports import Record
from omni.domain.contracts import BusinessError

FORMAT = "omni-candidate-smoke-1"
CODE = (
    "import sys\n"
    "from pathlib import Path\n"
    "root = Path(sys.argv[1]).resolve()\n"
    "import omni\n"
    "path = Path(omni.__file__).resolve()\n"
    "assert root in path.parents or path == root / 'omni' / '__init__.py', (root, path)\n"
    f"assert all((root / 'omni/web_assets' / name).is_file() for name in {WORKWEB_PACKAGE_FILES!r})\n"
)
ENVIRONMENT_CODE = (
    "import sys\n"
    "from pathlib import Path\n"
    "root = Path(sys.argv[1]).resolve()\n"
    "import omni\n"
    "path = Path(omni.__file__).resolve()\n"
    "assert path.is_relative_to(root) and Path(sys.prefix).resolve() == root\n"
    f"assert all((path.parent / 'web_assets' / name).is_file() for name in {WORKWEB_PACKAGE_FILES!r})\n"
)


def invalid(code: str = "smoke_invalid") -> BusinessError:
    return BusinessError(code, "Smoke-test only a prepared candidate tree", status=422)


def smoke_candidate(paths: InstancePaths, sha256: str) -> Record:
    stage = paths.home / "updates" / sha256[:16]
    prepared_path = stage / "prepared.json"
    tree = stage / "tree"
    if not prepared_path.is_file() or not tree.is_dir():
        raise invalid("smoke_not_prepared")
    try:
        prepared = json.loads(prepared_path.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeError):
        raise invalid("smoke_receipt_invalid") from None
    if (
        not isinstance(prepared, dict)
        or cast(dict[str, object], prepared).get("format") != PREPARED_FORMAT
        or cast(dict[str, object], prepared).get("wheel_sha256") != sha256
    ):
        raise invalid("smoke_receipt_invalid")
    result_path = stage / "smoke.json"
    installed = installed_environment(stage, sha256)
    mode = "venv" if installed is not None else "tree"
    environment_sha256 = (
        hashlib.sha256(read_private(stage / "environment.json")).hexdigest() if installed is not None else ""
    )
    if result_path.is_file():
        try:
            existing = json.loads(result_path.read_text(encoding="utf-8"))
        except (ValueError, OSError, UnicodeError):
            raise invalid("smoke_receipt_invalid") from None
        if not isinstance(existing, dict):
            raise invalid("smoke_receipt_invalid")
        receipt = cast(Record, existing)
        if (
            receipt.get("format") != FORMAT
            or receipt.get("wheel_sha256") != sha256
            or receipt.get("verified") is not True
        ):
            raise invalid("smoke_receipt_invalid")
        if receipt.get("mode", "tree") == mode and receipt.get("environment_sha256", "") == environment_sha256:
            return {"format": FORMAT, "written": False, **receipt}
    environment = {**os.environ, "PYTHONPATH": str(tree), "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        command = (
            [str(installed["python"]), "-I", "-c", ENVIRONMENT_CODE, str(installed["venv"])]
            if installed is not None
            else [sys.executable, "-c", CODE, str(tree)]
        )
        completed = subprocess.run(
            command,
            cwd=tree,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise invalid("smoke_failed") from exc
    if completed.returncode != 0:
        raise invalid("smoke_failed")
    result: Record = {
        "format": FORMAT,
        "wheel_sha256": sha256,
        "python": sys.version.split()[0],
        "verified": True,
        "mode": mode,
        "environment_sha256": environment_sha256,
        "executable": str(installed["python"]) if installed is not None else sys.executable,
    }
    durable_json(result_path, result)
    private_path(result_path)
    return {"written": True, **result}
