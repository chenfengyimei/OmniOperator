"""Offline validation for portable V2 and the Windows repository."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [f"agent/src/omni/{name}" for name in ("domain", "application", "adapters", "composition")]
WINDOWS_UIA_TESTS = (
    "agent/tests/v2/platforms/common/test_v2_desktop_observation_native.py",
    "agent/tests/v2/platforms/common/test_v2_foreground_worker.py",
)
WINDOWS_UI_DIRECTORY = ROOT / "agent/tests/v2/ui"


def root_ui_files() -> list[str]:
    """Root-level browser tests that must also run without parallel browser contention."""
    return sorted(
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "agent/tests").glob("test_*.py")
        if "ui_browser" in path.read_text(encoding="utf-8")
    )


def windows_ui_files() -> list[str]:
    v2_ui = sorted(path.relative_to(ROOT).as_posix() for path in WINDOWS_UI_DIRECTORY.glob("test_*.py"))
    return sorted([*v2_ui, *root_ui_files()])


def pyright_command() -> list[str]:
    """Portable checks use the repository's declared strict scope, same as the fast lane."""
    return [sys.executable, "-m", "pyright", "--project", "pyrightconfig.strict.json"]


def test_files(root: Path) -> list[str]:
    """Discover the nested suite explicitly; an empty suite is a broken gate."""
    tests = sorted((root / "agent/tests/v2").rglob("test_v2_*.py"))
    if not tests:
        raise ValueError("V2 test suite is empty")
    return [str(path.relative_to(root)) for path in tests]


def windows_ui_shard(evidence: Path, index: int, count: int) -> int:
    """Run one deterministic, serial shard of the Windows UI/browser suite."""
    if count < 1 or not 0 <= index < count:
        raise ValueError("windows UI shard index must be within 0 <= index < count")
    files = windows_ui_files()
    if not files:
        raise ValueError("Windows UI suite is empty")
    selected = [name for position, name in enumerate(files) if position % count == index]
    if not selected:
        return 0
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-n",
            "0",
            "-c",
            str(ROOT / "pyproject.toml"),
            *selected,
            f"--junitxml={evidence / f'pytest-ui-{index}.xml'}",
        ],
        cwd=ROOT,
        check=False,
    )
    return result.returncode


def windows_repository_tests(evidence: Path, part: str, *, exclude_ui: bool = False) -> int:
    pytest = [sys.executable, "-m", "pytest", "-q", "-c", str(ROOT / "pyproject.toml")]
    status = 0
    if part in {"all", "native"}:
        # Run native compilation and owned desktop windows without other test workers.
        native = subprocess.run(
            [
                *pytest,
                "-n",
                "0",
                *WINDOWS_UIA_TESTS,
                f"--junitxml={evidence / 'pytest-windows-native.xml'}",
            ],
            cwd=ROOT,
            check=False,
        )
        status = native.returncode
    if part in {"all", "remaining"}:
        ignored = [*(f"--ignore={path}" for path in WINDOWS_UIA_TESTS)]
        if exclude_ui:
            ignored.append(f"--ignore={WINDOWS_UI_DIRECTORY.relative_to(ROOT).as_posix()}")
            ignored.extend(f"--ignore={name}" for name in root_ui_files())
        remaining = subprocess.run(
            [
                *pytest,
                *ignored,
                f"--junitxml={evidence / 'pytest.xml'}",
            ],
            cwd=ROOT,
            check=False,
        )
        status = status or remaining.returncode
    return status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, default=ROOT / "temp/build/v2-ci")
    parser.add_argument(
        "--windows-repository",
        nargs="?",
        const="all",
        choices=("all", "native", "remaining"),
        help="Run the Windows repository suite or one of its two parts",
    )
    parser.add_argument(
        "--windows-exclude-ui",
        action="store_true",
        help="Exclude agent/tests/v2/ui from --windows-repository remaining (run via --windows-ui-shard)",
    )
    parser.add_argument("--windows-ui-shard", type=int, default=None, help="Serial Windows UI shard index")
    parser.add_argument("--windows-ui-shards", type=int, default=1, help="Total number of Windows UI shards")
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    if args.windows_ui_shard is not None:
        return windows_ui_shard(args.evidence, args.windows_ui_shard, args.windows_ui_shards)
    if args.windows_repository:
        return windows_repository_tests(args.evidence, args.windows_repository, exclude_ui=args.windows_exclude_ui)
    tests = [*test_files(ROOT), "agent/tests/test_filesystem_guard.py"]
    commands = [
        [sys.executable, "-m", "ruff", "check", *SOURCES, *tests],
        [sys.executable, "-m", "ruff", "format", "--check", *SOURCES, *tests],
        pyright_command(),
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            *tests,
            "--junitxml",
            str(args.evidence / "pytest.xml"),
        ],
    ]
    for command in commands:
        result = subprocess.run(command, cwd=ROOT, check=False)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
