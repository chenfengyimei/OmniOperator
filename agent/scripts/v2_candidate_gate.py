"""Read-only V2 Windows offline-candidate gate; never imports V1, runs acceptance, or authorizes release.

The gate accepts two full-suite evidence modes for the ``full_pytest`` check:

* ``single`` (legacy, no ``mode`` field): one complete JUnit report that must contain
  every collected node and no failure, error or skip.
* ``windows_segmented``: the official Windows repository split. ``scripts/ci_v2.py``
  declares the native scope (``WINDOWS_UIA_TESTS``); the native report must contain
  exactly the collected nodes of that scope and the remaining report must contain
  exactly the complement. Both reports must come from a successful execution with
  recorded commands, exit codes, environments and artifact hashes. Platform skips
  stay visible but only close when the exact node is registered in the explicit
  platform-skip contract (scope, original reason, allowed platforms, dependency)
  and a same-source native pass receipt proves it; unknown environment skips fail.
  A historical full-suite run may be attached as non-authoritative
  evidence for parallel flakiness and is never used to claim a green candidate.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

CHECKS = (
    "full_pytest",
    "strict_types",
    "ruff",
    "python_format",
    "frontend",
    "package",
    "windows_lifecycle",
    "business_ui",
)
SOURCE_DIRS = ("agent/src", "agent/tests", "agent/scripts", "scripts", "web", "WorkWeb", "deploy/v2")
CONFIGS = (
    "pyproject.toml",
    "agent/pyproject.toml",
    "agent/hatch_build.py",
    "uv.lock",
    "ruff.toml",
    "pyrightconfig.json",
    "pyrightconfig.strict.json",
    "README.md",
    ".gitattributes",
    ".gitignore",
    ".dockerignore",
    "start.bat",
    "CONTRIBUTING.md",
    "docs/v/reference/ARCHITECTURE.md",
    "docs/v/reference/TYPE_CHECKING.md",
    "docs/v/reference/UI_DESIGN_SYSTEM.md",
)
IGNORED = frozenset({"__pycache__", "node_modules", ".pytest_cache", ".ruff_cache", ".build", ".swiftpm"})
SHA = re.compile(r"[a-f0-9]{64}")
MAX_REPORT_BYTES = 32 * 1024 * 1024
GATE_VERSION = "omni-v2-candidate-gate-code-3"
SINGLE = "single"
SEGMENTED = "windows_segmented"
MODES = (SINGLE, SEGMENTED)
PROVENANCES = ("recorded", "derived_recorded", "official_reconstruction")
PLATFORM_RECEIPT_FORMAT = "omni-v2-platform-run-1"

# Explicit platform-skip contracts. A skip only closes when the exact node is registered
# here, the original pytest skip reason still equals the contract reason, the native pass
# receipt comes from one of the allowed platforms, and any dependency evidence is present.
# Ordinary tests that skip for unrelated environment reasons are unregistered and fail.
_MAC_LAUNCHER_TESTS = (
    "test_backend_uses_the_launchservices_transport_when_selected",
    "test_cancelled_launch_kills_the_launcher_process",
    "test_connect_wait_shares_the_callers_deadline",
    "test_failed_launch_removes_its_private_directory",
    "test_half_close_keeps_the_response_readable",
    "test_launch_accepts_validated_peer_and_serves_frames",
    "test_launch_rejects_a_launcher_that_fails",
    "test_launch_requires_the_connected_peer_to_be_the_fixed_executable",
    "test_launch_times_out_when_nothing_connects",
    "test_natural_exit_releases_the_transport_and_the_directory",
    "test_terminate_reclaims_a_lingering_helper",
)
_MAC_PREFLIGHT_TESTS = (
    "test_preflight_aligns_the_deployed_runtime_with_the_candidate_wheel",
    "test_preflight_cli_writes_a_private_report",
    "test_preflight_distinguishes_mismatch_unreadable_and_missing",
    "test_preflight_flags_dependency_and_installation_mismatches",
    "test_preflight_reports_invalid_fixed_installation_as_mismatch",
    "test_preflight_reports_missing_fixed_helper_with_precondition",
    "test_preflight_reports_ok_facts_for_a_coherent_candidate",
    "test_preflight_reports_permission_denial_distinctly",
)
_MAC_TRANSPORT_TESTS = (
    "test_control_round_trip_writes_the_isolated_fixture_and_releases_the_peer",
    "test_interrupted_holder_reclaims_and_the_rival_is_denied_without_a_frame",
    "test_peer_exit_after_the_write_frame_keeps_the_outcome_unknown",
    "test_peer_gone_before_connect_denies_dispatch_without_a_frame",
    "test_refused_launch_maps_to_native_unavailable_without_dispatching",
    "test_silent_peer_after_the_write_frame_reports_unknown_timeout",
)
PLATFORM_SKIP_ROWS = (
    *(
        (
            f"agent/tests/v2/platforms/macos/test_v2_macos_launcher.py::{name}",
            "Darwin/POSIX socket transport",
            ("macos",),
            None,
        )
        for name in _MAC_LAUNCHER_TESTS
    ),
    *(
        (
            f"agent/tests/v2/platforms/macos/test_v2_preflight_macos.py::{name}",
            "macOS candidate preflight",
            ("macos",),
            None,
        )
        for name in _MAC_PREFLIGHT_TESTS
    ),
    *(
        (
            f"agent/tests/v2/platforms/macos/test_v2_macos_transport_faults.py::{name}",
            "Darwin/POSIX socket transport",
            ("macos",),
            None,
        )
        for name in _MAC_TRANSPORT_TESTS
    ),
    (
        "agent/tests/v2/platforms/linux/test_v2_linux_bus.py::test_message_flag_uses_real_dbus_next_spelling",
        "could not import 'dbus_next': No module named 'dbus_next'",
        ("linux",),
        "dbus_next",
    ),
    (
        "agent/tests/test_filesystem_guard.py::test_directory_relative_cleanup_respects_the_descriptor_base",
        "POSIX directory descriptors",
        ("linux", "macos"),
        None,
    ),
    (
        "agent/tests/v2/core/test_v2_persona_growth.py::test_linked_cache_file_is_rejected",
        "file symlinks require extra Windows privileges",
        ("linux", "macos"),
        None,
    ),
)
PLATFORM_SKIP_CONTRACTS: dict[str, dict[str, object]] = {
    nodeid: {"reason": reason, "platforms": frozenset(platforms), "dependency": dependency}
    for nodeid, reason, platforms, dependency in PLATFORM_SKIP_ROWS
}


def _no_links(path: Path) -> None:
    if any(p.is_symlink() or p.is_junction() for p in (path, *path.parents)):
        raise ValueError("linked_path")


def _hash(path: Path) -> str:
    _no_links(path)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def _json(path: Path):
    _no_links(path)
    with path.open("rb") as stream:
        raw = stream.read(MAX_REPORT_BYTES + 1)
    if len(raw) > MAX_REPORT_BYTES:
        raise ValueError("report_too_large")
    return json.loads(raw)


def capture_source(root: Path) -> dict[str, object]:
    _no_links(root)
    files = set()
    for name in SOURCE_DIRS:
        directory = root / name
        _no_links(directory)
        if not directory.is_dir():
            raise ValueError("missing_source_directory")
        for base, directories, names in os.walk(directory, followlinks=False):
            directories[:] = sorted(d for d in directories if d not in IGNORED)
            for child in directories:
                _no_links(Path(base) / child)
            for child in names:
                path = Path(base) / child
                if path.suffix in {".pyc", ".pyo"}:
                    continue
                files.add(path.relative_to(root).as_posix())
                if len(files) > 16384:
                    raise ValueError("too_many_source_files")
    files.update(name for name in CONFIGS if (root / name).is_file())
    # Include contracts used by documentation guards. Progress/evidence records stay outside the code identity.
    files.update(p.relative_to(root).as_posix() for p in (root / "docs/v/reference").glob("V2_*.md"))
    rows = {name: _hash(root / name) for name in sorted(files)}
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"format": "omni-v2-candidate-source-1", "source_sha256": digest, "files": rows}


def _artifact(folder: Path, descriptor) -> Path:
    if not isinstance(descriptor, dict) or set(descriptor) != {"path", "sha256"}:
        raise ValueError("invalid_artifact")
    name, digest = descriptor["path"], descriptor["sha256"]
    if not isinstance(name, str) or not isinstance(digest, str) or SHA.fullmatch(digest) is None:
        raise ValueError("invalid_artifact")
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts or ":" in name or "\\" in name:
        raise ValueError("unsafe_artifact")
    path = folder / relative
    if not path.resolve().is_relative_to(folder.resolve()) or _hash(path) != digest:
        raise ValueError("artifact_hash_mismatch")
    return path


def _junit_node(case: ET.Element) -> str:
    parts = case.get("classname", "").split(".")
    if parts[0] == "agent":
        parts = parts[1:]
    module = next((i for i, name in enumerate(parts) if name.startswith("test_")), None)
    if module is None or not case.get("name"):
        raise ValueError("invalid_junit_node")
    return "agent/" + "/".join(parts[: module + 1]) + ".py::" + "::".join([*parts[module + 1 :], case.get("name", "")])


def _junit(folder: Path, descriptor, *, what: str = "junit", strict_counts: bool = False) -> dict[str, object]:
    """Parse one raw pytest JUnit report and prove its counters match its cases."""
    path = _artifact(folder, descriptor)
    if path.stat().st_size > MAX_REPORT_BYTES:
        raise ValueError(f"{what}_report_too_large")
    raw = path.read_bytes()
    if b"<!" in raw:
        raise ValueError(f"invalid_{what}")
    try:
        tree = ET.fromstring(raw)
    except ET.ParseError:
        raise ValueError(f"invalid_{what}") from None
    cases = list(tree.iter("testcase"))
    nodes: dict[str, dict[str, object]] = {}
    for case in cases:
        node = _junit_node(case)
        if node in nodes:
            raise ValueError(f"duplicate_{what}_node")
        tags = tuple(tag for tag in ("failure", "error", "skipped") if case.find(tag) is not None)
        message = next(
            (case.find(tag).get("message", "") for tag in tags if case.find(tag) is not None),
            "",
        )
        nodes[node] = {"tags": tags, "message": message}
    suites = list(tree.iter("testsuite"))
    summary = {
        key: sum(int(suite.get(key, "0")) for suite in suites) for key in ("tests", "failures", "errors", "skipped")
    }
    declared_counts = {
        key: any(suite.get(key) is not None for suite in suites) for key in ("tests", "failures", "errors", "skipped")
    }
    if (strict_counts or declared_counts["tests"]) and summary["tests"] != len(cases):
        raise ValueError(f"{what}_summary_mismatch")
    for tag in ("failure", "error"):
        if (strict_counts or declared_counts[tag + "s"]) and summary[tag + "s"] != sum(
            tag in value["tags"] for value in nodes.values()
        ):
            raise ValueError(f"{what}_summary_mismatch")
    if (strict_counts or declared_counts["skipped"]) and summary["skipped"] != sum(
        "skipped" in value["tags"] for value in nodes.values()
    ):
        raise ValueError(f"{what}_summary_mismatch")
    return {"nodes": nodes, "summary": summary, "sha256": descriptor["sha256"], "cases": len(cases)}


def _pytest_command(command: object, *, collect: bool = False) -> None:
    if not isinstance(command, list) or not command or not all(isinstance(arg, str) for arg in command):
        raise ValueError("invalid_pytest_command")
    try:
        module = command.index("-m")
    except ValueError:
        raise ValueError("invalid_pytest_command") from None
    if module not in (1, 2) or command[module + 1 : module + 2] != ["pytest"]:
        raise ValueError("invalid_pytest_command")
    if module == 2 and command[1] != "-I":
        raise ValueError("invalid_pytest_command")
    arguments = iter(command[module + 2 :])
    seen_collect = False
    for argument in arguments:
        if argument == "-n":
            if next(arguments, "") not in {"0", "1", "2", "3", "4", "auto"}:
                raise ValueError("invalid_pytest_workers")
        elif argument == "--worker-diagnostics":
            if not next(arguments, ""):
                raise ValueError("invalid_diagnostics_path")
        elif argument == "--collect-only":
            seen_collect = True
        elif argument not in {"-q", "--tb=short", "--dist=loadfile"} and not argument.startswith("--junitxml="):
            raise ValueError("scoped_pytest_cannot_satisfy_full_suite")
    if seen_collect != collect:
        raise ValueError("invalid_pytest_collection_mode")


def _full_suite(folder: Path, artifacts: dict) -> None:
    collected = _collection(folder, artifacts)
    junit = _junit(folder, artifacts["junit"])
    if any(value["tags"] for value in junit["nodes"].values()):
        raise ValueError("full_suite_has_failures_or_skips")
    if set(junit["nodes"]) != set(collected):
        raise ValueError("full_suite_collection_mismatch")


def _collection(folder: Path, artifacts: dict) -> list[str]:
    collected = _json(_artifact(folder, artifacts["collected"]))
    if (
        not isinstance(collected, list)
        or not collected
        or not all(isinstance(node, str) and node for node in collected)
    ):
        raise ValueError("invalid_collection")
    if len(collected) != len(set(collected)):
        raise ValueError("duplicate_collection")
    return collected


def _declared_native_scope(root: Path) -> tuple[str, ...]:
    """Read the official native scope from the candidate's own ``scripts/ci_v2.py``."""
    path = root / "scripts/ci_v2.py"
    if not path.is_file():
        raise ValueError("missing_ci_v2")
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        raise ValueError("invalid_ci_v2") from None
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "WINDOWS_UIA_TESTS"
            and isinstance(node.value, ast.Tuple)
        ):
            scope = []
            for element in node.value.elts:
                if not isinstance(element, ast.Constant) or not isinstance(element.value, str) or not element.value:
                    raise ValueError("invalid_native_scope")
                scope.append(element.value)
            if not scope or len(scope) != len(set(scope)):
                raise ValueError("invalid_native_scope")
            return tuple(scope)
    raise ValueError("missing_native_scope")


def _resolve(root: Path, value: str) -> Path:
    candidate = Path(value)
    return candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()


def _segment_command(command: object, kind: str, root: Path, declared: tuple[str, ...]) -> dict[str, object]:
    """Reject any selection, filtering or exclusion the official ``ci_v2.py`` split does not declare."""
    if not isinstance(command, list) or not command or not all(isinstance(arg, str) and arg for arg in command):
        raise ValueError("invalid_pytest_command")
    try:
        module = command.index("-m")
    except ValueError:
        raise ValueError("invalid_pytest_command") from None
    if module < 1 or command[module + 1 : module + 2] != ["pytest"]:
        raise ValueError("invalid_pytest_command")
    tail = command[module + 2 :]
    junitxml: list[str] = []
    positionals: list[str] = []
    ignores: list[str] = []
    workers: str | None = None
    index = 0
    while index < len(tail):
        argument = tail[index]
        if argument == "-q":
            index += 1
        elif argument == "-c":
            value = tail[index + 1] if index + 1 < len(tail) else ""
            if not value or _resolve(root, value) != (root / "pyproject.toml").resolve():
                raise ValueError("undeclared_pytest_config")
            index += 2
        elif argument == "-n":
            value = tail[index + 1] if index + 1 < len(tail) else ""
            if value not in {"0", "1", "2", "3", "4", "auto"}:
                raise ValueError("invalid_pytest_workers")
            workers = value
            index += 2
        elif argument == "--dist=loadfile":
            index += 1
        elif argument == "--worker-diagnostics":
            value = tail[index + 1] if index + 1 < len(tail) else ""
            if not value:
                raise ValueError("invalid_diagnostics_path")
            index += 2
        elif argument.startswith("--junitxml="):
            junitxml.append(argument.split("=", 1)[1])
            index += 1
        elif argument.startswith("--ignore=") and kind == "remaining":
            ignores.append(argument.split("=", 1)[1])
            index += 1
        elif argument.startswith("-"):
            raise ValueError("undeclared_pytest_flag")
        else:
            positionals.append(argument)
            index += 1
    if len(junitxml) != 1 or not junitxml[0]:
        raise ValueError("missing_junitxml")
    expected_native = [(root / name).resolve() for name in declared]
    if kind == "native":
        if ignores:
            raise ValueError("undeclared_pytest_exclusion")
        if workers != "0":
            raise ValueError("native_segment_requires_serial")
        if any("::" in value for value in positionals):
            raise ValueError("native_segment_selection_mismatch")
        resolved = [_resolve(root, value) for value in positionals]
        if len(resolved) != len(expected_native) or set(resolved) != set(expected_native):
            raise ValueError("native_segment_selection_mismatch")
    else:
        if positionals:
            raise ValueError("remaining_segment_has_positional_selection")
        resolved = [_resolve(root, value) for value in ignores]
        if len(resolved) != len(expected_native) or set(resolved) != set(expected_native):
            raise ValueError("remaining_segment_partition_mismatch")
    return {"workers": workers, "junitxml": junitxml[0], "positionals": positionals, "ignores": ignores}


def _environment(report: dict) -> dict[str, str]:
    environment = report.get("environment")
    if not isinstance(environment, dict) or not {"system", "machine", "python", "pytest"} <= set(environment):
        raise ValueError("missing_environment")
    if not all(
        isinstance(environment[name], str) and environment[name] for name in ("system", "machine", "python", "pytest")
    ):
        raise ValueError("invalid_environment")
    if environment["system"] != "Windows":
        raise ValueError("wrong_execution_environment")
    return environment


def _exit_receipt(folder: Path, descriptor) -> str:
    path = _artifact(folder, descriptor)
    if path.stat().st_size > 4096:
        raise ValueError("invalid_exit_receipt")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ValueError("invalid_exit_receipt") from None
    if re.search(r"(^|\s)[A-Z_]*RC=0(\s|$)", text) is None:
        raise ValueError("segment_exit_code_not_success")
    return text


def _segment(folder: Path, report: dict, kind: str, expected: set[str], root: Path, declared: tuple[str, ...]) -> dict:
    segments = report.get("segments")
    if not isinstance(segments, dict) or set(segments) != {"native", "remaining"}:
        raise ValueError("missing_segments")
    segment = segments[kind]
    allowed = {"command", "returncode", "junit", "command_provenance", "command_source"}
    if kind == "remaining":
        allowed |= {"console", "exit_receipt", "duration_seconds", "origin"}
    else:
        allowed |= {"console", "origin"}
    if not isinstance(segment, dict) or not {"command", "returncode", "junit"} <= set(segment):
        raise ValueError("invalid_segment")
    if set(segment) - allowed:
        raise ValueError("unknown_segment_field")
    if type(segment["returncode"]) is not int or segment["returncode"] != 0:
        raise ValueError(f"{kind}_segment_failed")
    provenance = segment.get("command_provenance")
    if provenance not in PROVENANCES:
        raise ValueError("missing_command_provenance")
    _segment_command(segment["command"], kind, root, declared)
    junit = _junit(folder, segment["junit"], what=f"{kind}_segment", strict_counts=True)
    if set(junit["nodes"]) != expected:
        extra = sorted(set(junit["nodes"]) - expected)[:3]
        missing = sorted(expected - set(junit["nodes"]))[:3]
        raise ValueError(f"{kind}_segment_partition_mismatch:extra={extra}:missing={missing}")
    if any("failure" in value["tags"] or "error" in value["tags"] for value in junit["nodes"].values()):
        raise ValueError(f"{kind}_segment_has_failures")
    if kind == "native" and any("skipped" in value["tags"] for value in junit["nodes"].values()):
        raise ValueError("native_segment_has_skips")
    if "console" in segment:
        _artifact(folder, segment["console"])
    if provenance == "official_reconstruction" and not {"console", "exit_receipt"} <= set(segment):
        raise ValueError("reconstructed_command_needs_console_and_exit_receipt")
    if "exit_receipt" in segment:
        _exit_receipt(folder, segment["exit_receipt"])
    if "duration_seconds" in segment and (
        type(segment["duration_seconds"]) not in (int, float) or segment["duration_seconds"] <= 0
    ):
        raise ValueError("invalid_segment_duration")
    skipped = sum("skipped" in value["tags"] for value in junit["nodes"].values())
    return {
        "returncode": segment["returncode"],
        "command_provenance": provenance,
        "junit_sha256": junit["sha256"],
        "cases": junit["cases"],
        "passed": junit["cases"] - skipped,
        "skipped": skipped,
        "nodes": junit["nodes"],
        "duration_seconds": segment.get("duration_seconds"),
    }


def _platform_contract(nodeid: str) -> dict[str, object] | None:
    """Return the explicit platform-skip contract for one exact nodeid, or None when unregistered."""
    return PLATFORM_SKIP_CONTRACTS.get(nodeid)


def _receipt_command(command: object, nodes: list[str]) -> None:
    if not isinstance(command, list) or not command or not all(isinstance(arg, str) and arg for arg in command):
        raise ValueError("invalid_receipt_command")
    try:
        module = command.index("-m")
    except ValueError:
        raise ValueError("invalid_receipt_command") from None
    if module < 1 or command[module + 1 : module + 2] != ["pytest"]:
        raise ValueError("invalid_receipt_command")
    tail = command[module + 2 :]
    positionals: list[str] = []
    index = 0
    while index < len(tail):
        argument = tail[index]
        if argument in {"-q"}:
            index += 1
        elif argument in {"-n", "-c"}:
            value = tail[index + 1] if index + 1 < len(tail) else ""
            if not value:
                raise ValueError("invalid_receipt_command")
            index += 2
        elif argument.startswith("--junitxml="):
            if not argument.split("=", 1)[1]:
                raise ValueError("invalid_receipt_command")
            index += 1
        elif argument.startswith("-"):
            raise ValueError("undeclared_receipt_flag")
        else:
            positionals.append(argument)
            index += 1
    for node in nodes:
        if node not in positionals and node.split("::", 1)[0] not in positionals:
            raise ValueError("receipt_command_node_missing")


def _platform_skips(
    folder: Path, report: dict, skips: dict[str, dict], source_sha256: str, candidate: dict | None
) -> tuple[list[dict], list[str]]:
    """Close a skipped node only when an explicit contract registers it and its receipt proves it."""
    entries = report.get("platform_skip_evidence", [])
    if not isinstance(entries, list):
        raise ValueError("invalid_platform_skip_evidence")
    proven: dict[str, dict] = {}
    handled: set[str] = set()
    blockers: list[str] = []
    for descriptor in entries:
        try:
            path = _artifact(folder, descriptor)
            receipt = _json(path)
            if not isinstance(receipt, dict) or receipt.get("format") != PLATFORM_RECEIPT_FORMAT:
                raise ValueError("invalid_platform_receipt")
            allowed_receipt = {
                "format",
                "platform",
                "source_sha256",
                "environment",
                "command",
                "returncode",
                "nodeids",
                "junit",
                "commit",
                "tree",
                "notes",
            }
            if set(receipt) - allowed_receipt or not {
                "platform",
                "source_sha256",
                "environment",
                "command",
                "returncode",
                "nodeids",
                "junit",
            } <= set(receipt):
                raise ValueError("invalid_platform_receipt")
            platform = receipt["platform"]
            if platform not in {"macos", "linux"}:
                raise ValueError("invalid_platform")
            if receipt["source_sha256"] != source_sha256:
                raise ValueError("platform_receipt_source_mismatch")
            if candidate is not None and (receipt.get("commit"), receipt.get("tree")) != (
                candidate["commit"],
                candidate["tree"],
            ):
                raise ValueError("platform_receipt_candidate_mismatch")
            nodes = receipt["nodeids"]
            if not isinstance(nodes, list) or not nodes or not all(isinstance(node, str) and node for node in nodes):
                raise ValueError("invalid_platform_nodeids")
            if len(nodes) != len(set(nodes)):
                raise ValueError("duplicate_platform_nodeid")
            environment = receipt["environment"]
            if not isinstance(environment, dict) or not {"system", "machine", "python", "pytest"} <= set(environment):
                raise ValueError("invalid_platform_environment")
            expected_system = {"macos": "Darwin", "linux": "Linux"}[platform]
            if environment["system"] != expected_system:
                raise ValueError("platform_environment_mismatch")
            if type(receipt["returncode"]) is not int or receipt["returncode"] != 0:
                raise ValueError("platform_run_failed")
            _receipt_command(receipt["command"], nodes)
            junit = _junit(folder, receipt["junit"], what="platform_receipt", strict_counts=True)
            if set(junit["nodes"]) != set(nodes):
                raise ValueError("platform_receipt_junit_mismatch")
            if any(value["tags"] for value in junit["nodes"].values()):
                raise ValueError("platform_receipt_not_passing")
        except (ValueError, OSError, KeyError, TypeError) as exc:
            blockers.append(f"platform_skip_receipt_invalid:{type(exc).__name__}:{exc}")
            continue
        for node in nodes:
            if node not in skips:
                blockers.append(f"platform_proof_for_running_test:{node}")
                continue
            if node in proven:
                blockers.append(f"platform_skip_duplicate_proof:{node}")
                continue
            contract = _platform_contract(node)
            if contract is None:
                blockers.append(f"platform_skip_unregistered:{node}")
                handled.add(node)
                continue
            message = skips[node]["message"]
            if message != contract["reason"]:
                blockers.append(f"platform_skip_reason_mismatch:{node}")
                handled.add(node)
                continue
            if platform not in contract["platforms"]:
                blockers.append(f"platform_skip_wrong_platform:{node}:{platform}")
                handled.add(node)
                continue
            dependency = contract["dependency"]
            imported = re.match(r"could not import '([^']+)':", message)
            if dependency is None and imported:
                blockers.append(f"platform_skip_dependency_contract_mismatch:{node}")
                handled.add(node)
                continue
            if dependency is not None:
                if imported is None or imported.group(1) != dependency:
                    blockers.append(f"platform_skip_dependency_contract_mismatch:{node}")
                    handled.add(node)
                    continue
                packages = environment.get("packages", {})
                listed = (
                    (packages.get(dependency) or packages.get(dependency.replace("_", "-")))
                    if isinstance(packages, dict)
                    else None
                )
                if not listed:
                    blockers.append(f"platform_skip_dependency_unproven:{node}:{dependency}")
                    handled.add(node)
                    continue
            proven[node] = {
                "nodeid": node,
                "platform": platform,
                "reason": message,
                "receipt_sha256": descriptor["sha256"],
                "environment": environment,
                "junit_sha256": receipt["junit"]["sha256"],
            }
    for node in sorted(set(skips) - set(proven)):
        if node not in handled:
            blockers.append(f"platform_skip_unproven:{node}")
    return [proven[node] for node in sorted(proven)], blockers


def _historical(folder: Path, report: dict, collected: list[str], skips: dict[str, dict]) -> dict | None:
    section = report.get("historical_full_suite")
    if section is None:
        return None
    if (
        not isinstance(section, dict)
        or "junit" not in section
        or set(section) - {"junit", "collected", "returncode", "origin", "notes"}
    ):
        raise ValueError("invalid_historical_full_suite")
    junit = _junit(folder, section["junit"], what="historical", strict_counts=True)
    if set(junit["nodes"]) != set(collected):
        raise ValueError("historical_collection_mismatch")
    if "collected" in section and _collection(folder, section) != collected:
        raise ValueError("historical_collection_mismatch")
    historical_skips = {node for node, value in junit["nodes"].items() if "skipped" in value["tags"]}
    if historical_skips != set(skips):
        raise ValueError("historical_skip_mismatch")
    failures = sorted(
        node for node, value in junit["nodes"].items() if "failure" in value["tags"] or "error" in value["tags"]
    )
    return {
        "junit_sha256": section["junit"]["sha256"],
        "returncode": section.get("returncode"),
        "failures": failures,
        "skips": len(historical_skips),
    }


def _windows_segmented(
    folder: Path, root: Path, report: dict, artifacts: dict, source_sha256: str, candidate: dict | None
) -> tuple[dict[str, object], list[str]]:
    if candidate is None:
        raise ValueError("missing_candidate_identity")
    collected = _collection(folder, artifacts)
    declared = _declared_native_scope(root)
    declared_set = set(declared)
    native_expected = {node for node in collected if node.split("::", 1)[0] in declared_set}
    remaining_expected = set(collected) - native_expected
    if not native_expected:
        raise ValueError("native_scope_not_collected")
    environment = _environment(report)
    if (environment.get("commit"), environment.get("tree")) != (candidate["commit"], candidate["tree"]):
        raise ValueError("environment_candidate_mismatch")
    if type(report.get("returncode")) is not int or report["returncode"] != 0:
        raise ValueError("segmented_runner_failed")
    _pytest_command(report.get("collection_command"), collect=True)
    if type(report.get("collection_returncode")) is not int or report["collection_returncode"] != 0:
        raise ValueError("collection_failed")
    native = _segment(folder, report, "native", native_expected, root, declared)
    remaining = _segment(folder, report, "remaining", remaining_expected, root, declared)
    if set(native["nodes"]) & set(remaining["nodes"]):
        raise ValueError("segment_overlap")
    if set(native["nodes"]) | set(remaining["nodes"]) != set(collected):
        raise ValueError("segment_union_mismatch")
    if native["cases"] != len(native_expected) or remaining["cases"] != len(remaining_expected):
        raise ValueError("segment_coverage_mismatch")
    skips = {node: value for node, value in remaining["nodes"].items() if "skipped" in value["tags"]}
    if len(skips) != remaining["cases"] - remaining["passed"]:
        raise ValueError("segment_skip_count_mismatch")
    proven, skip_blockers = _platform_skips(folder, report, skips, source_sha256, candidate)
    historical = _historical(folder, report, collected, skips)
    info = {
        "mode": SEGMENTED,
        "collected": len(collected),
        "native": {
            "cases": native["cases"],
            "failed": 0,
            "skipped": 0,
            "returncode": native["returncode"],
            "junit_sha256": native["junit_sha256"],
            "command_provenance": native["command_provenance"],
        },
        "remaining": {
            "cases": remaining["cases"],
            "failed": 0,
            "skipped": len(skips),
            "returncode": remaining["returncode"],
            "junit_sha256": remaining["junit_sha256"],
            "command_provenance": remaining["command_provenance"],
            "duration_seconds": remaining["duration_seconds"],
        },
        "passed": native["passed"] + remaining["passed"],
        "skipped": len(skips),
        "environment": environment,
        "platform_skips": {
            "total": len(skips),
            "registered": len(PLATFORM_SKIP_CONTRACTS),
            "proven": len(proven),
            "unresolved": sorted(set(skips) - {entry["nodeid"] for entry in proven}),
            "proofs": proven,
        },
        "historical_full_suite": historical,
    }
    return info, skip_blockers


def assess(root: Path, manifest_path: Path) -> dict[str, object]:
    manifest = _json(manifest_path)
    if not isinstance(manifest, dict) or manifest.get("format") != "omni-v2-candidate-gate-1":
        raise ValueError("invalid_manifest")
    folder, blockers = manifest_path.parent, []
    snapshot = _json(_artifact(folder, manifest["source"]))
    current = capture_source(root)
    if snapshot != current:
        blockers.append("candidate_source_changed")
    checks = manifest.get("checks")
    if not isinstance(checks, dict) or set(checks) != set(CHECKS):
        raise ValueError("missing_or_unknown_check")
    candidate = manifest.get("candidate")
    if candidate is not None and (
        not isinstance(candidate, dict)
        or set(candidate) != {"commit", "tree"}
        or not all(
            isinstance(candidate[name], str) and re.fullmatch(r"[0-9a-f]{40}", candidate[name]) for name in candidate
        )
    ):
        raise ValueError("invalid_candidate_identity")
    mode: str | None = None
    segmented: dict[str, object] | None = None
    for kind in CHECKS:
        try:
            report = _json(_artifact(folder, checks[kind]))
            if (
                not isinstance(report, dict)
                or report.get("format") != "omni-v2-candidate-check-1"
                or report.get("kind") != kind
                or report.get("source_sha256") != current["source_sha256"]
                or type(report.get("returncode")) is not int
                or report["returncode"] != 0
                or not isinstance(report.get("command"), list)
                or not report["command"]
                or not all(isinstance(arg, str) for arg in report["command"])
            ):
                raise ValueError("failed_or_stale_report")
            artifacts = report.get("artifacts")
            if not isinstance(artifacts, dict) or not artifacts:
                raise ValueError("missing_check_artifacts")
            for descriptor in artifacts.values():
                _artifact(folder, descriptor)
            if kind == "full_pytest":
                report_mode = report.get("mode", SINGLE)
                if report_mode not in MODES:
                    raise ValueError("unknown_full_suite_mode")
                if report_mode == SEGMENTED and "segments" not in report:
                    raise ValueError("missing_segments")
                if report_mode == SINGLE and "segments" in report:
                    raise ValueError("segments_declared_without_mode")
                mode = report_mode
                if report_mode == SEGMENTED:
                    segmented, skip_blockers = _windows_segmented(
                        folder, root, report, artifacts, current["source_sha256"], candidate
                    )
                    blockers.extend(f"full_pytest:{item}" for item in skip_blockers)
                else:
                    _pytest_command(report["command"])
                    _pytest_command(report["collection_command"], collect=True)
                    if type(report.get("collection_returncode")) is not int or report["collection_returncode"] != 0:
                        raise ValueError("collection_failed")
                    _full_suite(folder, artifacts)
            elif kind == "strict_types":
                summary = _json(_artifact(folder, artifacts["pyright"]))["summary"]
                expected = len(_json(root / "pyrightconfig.strict.json")["include"])
                if summary["errorCount"] != 0 or summary["warningCount"] != 0 or summary["filesAnalyzed"] != expected:
                    raise ValueError("strict_scope_incomplete")
        except (ValueError, OSError, KeyError, TypeError, ET.ParseError) as exc:
            blockers.append(f"{kind}:{type(exc).__name__}:{exc}")
    return {
        "format": "omni-v2-candidate-assessment-1",
        "source_sha256": current["source_sha256"],
        "candidate": candidate,
        "verifier": {
            "format": "omni-v2-candidate-gate-code-1",
            "version": GATE_VERSION,
            "script_sha256": _hash(Path(__file__).resolve()),
        },
        "full_suite_mode": mode,
        "windows_segmented_evidence": segmented,
        "ready_for_windows_offline_review": not blockers,
        "blockers": blockers,
        "whole_v2_complete": False,
        "production_release_ready": False,
        "unverified_release_gates": ["real_accounts", "real_devices", "native_desktop", "24h", "other_platforms"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("snapshot", "assess"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.operation == "snapshot":
            result = capture_source(args.root.resolve())
        else:
            if args.manifest is None:
                parser.error("assess requires --manifest")
            result = assess(args.root.resolve(), args.manifest.resolve())
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output:
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(text + "\n")
        print(text)
        return 0 if args.operation == "snapshot" or result["ready_for_windows_offline_review"] else 1
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
