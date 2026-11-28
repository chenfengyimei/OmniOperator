"""Read-only macOS candidate preflight: identity facts, no install, no GUI, no TCC.

把分散在构建/依赖/安装脚本里的只读核对接成一个可复跑的预检：arm64 构建与签名水平、
helper 清单与可执行文件指纹、固定位置安装的互证、wheel 与依赖包指纹、可选实例的
installation.json 与仓库迁移头对齐。每个检查项给出 ok / mismatch / missing /
unreadable / denied 与实际核验出的事实；缺失输入登记为具体待验前置条件，而不是失败。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from omni.adapters.platform.desktop import macos_helper
from omni.domain.installation import validate_installation

ROOT = Path(__file__).resolve().parents[1]
HELPER_NAME = macos_helper.BUNDLE_NAME
MANIFEST_NAME = HELPER_NAME + ".build.json"
BUNDLE_FORMAT = "omni-macos-helper-build-1"
BUNDLE_DEP_FORMAT = "omni-dependency-bundle-1"
CODESIGN_TIMEOUT = 60


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_json(path: Path) -> tuple[dict | None, str]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except PermissionError:
        return None, "denied"
    except (OSError, UnicodeDecodeError):
        return None, "unreadable"
    except ValueError:
        return None, "unreadable"
    if not isinstance(value, dict):
        return None, "unreadable"
    return value, "ok"


def _codesign(arguments: list[str]) -> tuple[bool, str]:
    try:
        completed = subprocess.run(
            ["/usr/bin/codesign", *arguments],
            capture_output=True,
            text=True,
            timeout=CODESIGN_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, f"codesign unavailable: {error.__class__.__name__}"
    output = (completed.stdout + completed.stderr).strip()
    return completed.returncode == 0, output


def _migration_head() -> str | None:
    versions = ROOT / "src/omni/adapters/persistence/migrations/versions"
    revisions: dict[str, str] = {}
    referenced: set[str] = set()
    pattern = re.compile(r"^revision(?::\s*str)?\s*=\s*\"(v2_[0-9]{4})\"", re.M)
    down_pattern = re.compile(r"^down_revision(?::\s*str \| None)?\s*=\s*(?:\"(v2_[0-9]{4})\"|None)", re.M)
    try:
        files = sorted(versions.glob("*.py"))
    except OSError:
        return None
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        revision = pattern.search(text)
        if revision is None:
            continue
        revisions[revision.group(1)] = path.name
        down = down_pattern.search(text)
        if down is not None and down.group(1):
            referenced.add(down.group(1))
    heads = [revision for revision in revisions if revision not in referenced]
    if len(heads) != 1:
        return None
    return heads[0]


def check_helper_build(directory: Path | None) -> dict:
    if directory is None:
        return {"status": "missing", "detail": "--build 未提供；提供候选构建目录以核对构建身份"}
    manifest_path = directory / MANIFEST_NAME
    bundle = directory / HELPER_NAME
    executable = bundle / "Contents/MacOS" / macos_helper.EXECUTABLE
    if not manifest_path.exists():
        return {"status": "missing", "detail": f"构建目录缺少清单: {manifest_path}", "facts": {}}
    manifest, status = _load_json(manifest_path)
    if manifest is None:
        return {"status": status, "detail": f"构建清单无法读取: {manifest_path}", "facts": {}}
    for name, path in (("bundle", bundle), ("可执行文件", executable)):
        if not path.exists():
            return {"status": "missing", "detail": f"构建目录缺少{name}: {path}", "facts": manifest}
    if (
        manifest.get("format") != BUNDLE_FORMAT
        or manifest.get("bundle_id") != macos_helper.BUNDLE_ID
        or not isinstance(manifest.get("executable_sha256"), str)
    ):
        return {"status": "mismatch", "detail": "构建清单字段不符合 omni-macos-helper-build-1", "facts": manifest}
    facts: dict = {
        "executable_sha256": manifest["executable_sha256"],
        "architectures": manifest.get("architectures"),
        "signing": manifest.get("signing"),
        "created_at": manifest.get("created_at"),
        "dependency_lock_sha256": manifest.get("dependency_lock_sha256"),
    }
    try:
        actual = _sha256(executable)
    except PermissionError:
        return {"status": "denied", "detail": "构建可执行文件不可读（权限不足）", "facts": facts}
    except OSError:
        return {"status": "unreadable", "detail": "构建可执行文件无法读取", "facts": facts}
    if actual != manifest["executable_sha256"]:
        facts["actual_sha256"] = actual
        return {"status": "mismatch", "detail": "构建可执行文件与清单指纹不一致", "facts": facts}
    verified, _verify_output = _codesign(["--verify", "--strict", str(bundle)])
    facts["codesign_strict_verified"] = verified
    if not verified:
        return {"status": "mismatch", "detail": "codesign --verify --strict 未通过", "facts": facts}
    _, cdhash_output = _codesign(["-dv", str(bundle)])
    match = re.search(r"CDHash=\s*([0-9a-f]+)", cdhash_output)
    if match is not None:
        facts["cdhash"] = match.group(1)
    return {"status": "ok", "facts": facts}


def check_fixed_helper(build_facts: dict | None) -> dict:
    root = macos_helper.bundle_path()
    manifest_path = root.parent / MANIFEST_NAME
    if not root.exists() and not root.is_symlink():
        return {
            "status": "missing",
            "detail": "固定位置未安装 helper；按安装合同先显式归档旧候选再安装新候选",
            "facts": {},
        }
    try:
        resolved = macos_helper.resolve()
    except Exception as error:  # noqa: BLE001 -- any resolve refusal is the reported fact
        return {"status": "mismatch", "detail": f"固定安装互证拒绝: {error.code}", "facts": {}}
    if resolved is None:
        return {"status": "missing", "detail": "固定位置 bundle 存在但未通过解析", "facts": {}}
    facts: dict = {"resolved": str(resolved)}
    installed_manifest, status = _load_json(manifest_path)
    if installed_manifest is not None:
        facts["installed_executable_sha256"] = installed_manifest.get("executable_sha256")
        facts["installed_signing"] = installed_manifest.get("signing")
    elif status != "ok":
        facts["installed_manifest_status"] = status
    if build_facts is not None and "installed_executable_sha256" in facts:
        facts["same_candidate_as_build"] = bool(
            facts.get("installed_executable_sha256") == build_facts.get("executable_sha256")
        )
    return {"status": "ok", "facts": facts}


def check_wheel(path: Path | None) -> dict:
    if path is None:
        return {"status": "missing", "detail": "--wheel 未提供；提供候选 wheel 以登记其指纹", "facts": {}}
    if not path.is_file():
        return {"status": "missing", "detail": f"wheel 不存在: {path}", "facts": {}}
    try:
        facts = {"sha256": _sha256(path), "bytes": path.stat().st_size, "name": path.name}
    except PermissionError:
        return {"status": "denied", "detail": "wheel 不可读（权限不足）", "facts": {}}
    except OSError:
        return {"status": "unreadable", "detail": "wheel 无法读取", "facts": {}}
    return {"status": "ok", "facts": facts}


def check_dependency_bundle(directory: Path | None) -> dict:
    if directory is None:
        return {"status": "missing", "detail": "--deps 未提供；提供依赖包目录以核对 wheel 指纹", "facts": {}}
    manifest_path = directory / "manifest.json"
    if not manifest_path.is_file():
        return {"status": "missing", "detail": f"依赖包缺少 manifest.json: {manifest_path}", "facts": {}}
    manifest, status = _load_json(manifest_path)
    if manifest is None:
        return {"status": status, "detail": "依赖包清单无法读取", "facts": {}}
    wheels = manifest.get("wheels")
    if (
        manifest.get("format") != BUNDLE_DEP_FORMAT
        or not isinstance(wheels, list)
        or manifest.get("machine") != "arm64"
    ):
        return {
            "status": "mismatch",
            "detail": "依赖包清单不符合 omni-dependency-bundle-1/arm64",
            "facts": {
                "format": manifest.get("format"),
                "machine": manifest.get("machine"),
                "platform": manifest.get("platform"),
                "python": manifest.get("python"),
            },
        }
    facts = {"platform": manifest.get("platform"), "machine": manifest.get("machine"), "python": manifest.get("python")}
    for row in wheels:
        if not isinstance(row, dict) or not {"file", "bytes", "sha256"} <= set(row):
            return {"status": "mismatch", "detail": "依赖包清单存在不完整的 wheel 行", "facts": facts}
        wheel = directory / str(row["file"])
        if not wheel.is_file():
            facts["missing_wheel"] = row["file"]
            return {"status": "mismatch", "detail": "依赖包缺少清单中的 wheel", "facts": facts}
        try:
            size = wheel.stat().st_size
            digest = _sha256(wheel)
        except PermissionError:
            return {"status": "denied", "detail": f"wheel 不可读（权限不足）: {row['file']}", "facts": facts}
        except OSError:
            return {"status": "unreadable", "detail": f"wheel 无法读取: {row['file']}", "facts": facts}
        if size != row["bytes"] or digest != row["sha256"]:
            facts["mismatched_wheel"] = row["file"]
            return {"status": "mismatch", "detail": "依赖包 wheel 与清单指纹不一致", "facts": facts}
    facts["wheel_count"] = len(wheels)
    return {"status": "ok", "facts": facts}


def check_installation(home: Path | None) -> dict:
    if home is None:
        return {"status": "missing", "detail": "--home 未提供；提供测试实例目录以核对安装回执", "facts": {}}
    manifest_path = home / "installation.json"
    if not manifest_path.is_file():
        return {"status": "missing", "detail": f"实例缺少 installation.json: {manifest_path}", "facts": {}}
    manifest, status = _load_json(manifest_path)
    if manifest is None:
        return {"status": status, "detail": "installation.json 无法读取", "facts": {}}
    try:
        validated = validate_installation(manifest)
    except Exception:  # noqa: BLE001 -- an invalid receipt is a reported mismatch fact
        return {"status": "mismatch", "detail": "installation.json 不符合 omni-installation-1", "facts": manifest}
    head = _migration_head()
    facts = {
        "schema_version": validated["schema_version"],
        "code_head": validated["code_head"],
        "created_at": validated["created_at"],
        "repo_migration_head": head,
        "schema_aligned_with_repo": bool(head is not None and validated["schema_version"] == head),
    }
    if not facts["schema_aligned_with_repo"]:
        return {"status": "mismatch", "detail": "实例 schema 头与仓库迁移头不一致", "facts": facts}
    return {"status": "ok", "facts": facts}


def check_runtime(home: Path | None, wheel_sha256: str | None) -> dict:
    """Boot alignment: the deployed runtime receipt against the candidate wheel."""
    if home is None:
        return {"status": "missing", "detail": "--home 未提供；提供测试实例目录以核对运行回执", "facts": {}}
    runtime_path = home / "runtime" / "current.json"
    if not runtime_path.is_file():
        return {"status": "missing", "detail": f"实例缺少运行回执: {runtime_path}", "facts": {}}
    runtime, status = _load_json(runtime_path)
    if runtime is None:
        return {"status": status, "detail": "runtime/current.json 无法读取", "facts": {}}
    if runtime.get("format") != "omni-runtime-1" or not isinstance(runtime.get("wheel_sha256"), str):
        return {"status": "mismatch", "detail": "运行回执不符合 omni-runtime-1", "facts": runtime}
    facts = {
        "wheel_sha256": runtime["wheel_sha256"],
        "schema_version": runtime.get("schema_version"),
        "mode": runtime.get("mode"),
        "python_version": runtime.get("python_version"),
        "activated_at": runtime.get("activated_at"),
    }
    head = _migration_head()
    facts["schema_aligned_with_repo"] = bool(head is not None and runtime.get("schema_version") == head)
    if wheel_sha256 is not None:
        facts["same_wheel_as_candidate"] = bool(facts["wheel_sha256"] == wheel_sha256)
    if not facts["schema_aligned_with_repo"]:
        return {"status": "mismatch", "detail": "运行 schema 头与仓库迁移头不一致", "facts": facts}
    return {"status": "ok", "facts": facts}


def preflight(build: Path | None, wheel: Path | None, deps: Path | None, home: Path | None) -> dict:
    helper_build = check_helper_build(build)
    wheel_check = check_wheel(wheel)
    wheel_sha256 = wheel_check["facts"].get("sha256") if wheel_check["status"] == "ok" else None
    report = {
        "format": "omni-macos-preflight-1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "platform": {
            "machine": platform.machine(),
            "macos": platform.mac_ver()[0],
            "python": platform.python_version(),
        },
        "checks": {
            "helper_build": helper_build,
            "fixed_helper": check_fixed_helper(helper_build.get("facts") if helper_build["status"] == "ok" else None),
            "wheel": wheel_check,
            "dependency_bundle": check_dependency_bundle(deps),
            "installation": check_installation(home),
            "runtime": check_runtime(home, wheel_sha256 if isinstance(wheel_sha256, str) else None),
        },
    }
    report["pending"] = [
        detail
        for check in report["checks"].values()
        if check["status"] == "missing"
        for detail in [check.get("detail")]
    ]
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=None, help="候选 helper 构建目录")
    parser.add_argument("--wheel", type=Path, default=None, help="候选 wheel 文件")
    parser.add_argument("--deps", type=Path, default=None, help="依赖包目录")
    parser.add_argument("--home", type=Path, default=None, help="测试实例目录（installation.json 对齐）")
    parser.add_argument("--output", type=Path, default=None, help="JSON 报告输出路径")
    arguments = parser.parse_args()
    report = preflight(arguments.build, arguments.wheel, arguments.deps, arguments.home)
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if arguments.output is not None:
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(rendered, encoding="utf-8")
        os.chmod(arguments.output, 0o600)
    sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
