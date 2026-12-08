"""Default V2 commands and module entry preserve isolated homes, failure codes and explicit V1 fallback."""

import json
import os
import subprocess
import sys
import tomllib

import pytest
from omni_test_support.paths import REPOSITORY_ROOT as REPOSITORY_ROOT

from omni.composition import cli
from omni.composition.commands import CommandPlugin, register_commands

ROOT = REPOSITORY_ROOT


def test_registered_command_owns_argument_parsing_and_dispatch(tmp_path, monkeypatch):
    def configure(parser):
        parser.add_argument("--required", required=True)

    def run(args, paths):
        assert paths.home == tmp_path.resolve()
        assert args.required == "reviewed"
        return 7

    plugin = CommandPlugin("fixture", run, help="Fixture command", configure=configure)
    with pytest.raises(ValueError, match="Duplicate command: fixture"):
        register_commands(plugin, plugin)

    monkeypatch.setattr(cli, "COMMANDS", register_commands(plugin))
    assert "Fixture command" in cli.parser().format_help()
    with pytest.raises(SystemExit, match="2"):
        cli.main(["--home", str(tmp_path), "fixture"])
    assert cli.main(["--home", str(tmp_path), "fixture", "--required", "reviewed"]) == 7


def test_distribution_registers_one_web_launcher():
    scripts = tomllib.loads((ROOT / "agent/pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
    assert scripts["omni"] == scripts["omni-v2"] == "omni.composition.cli:main"
    assert {name: target for name, target in scripts.items() if name.startswith("omni-web")} == {
        "omni-web": "omni.composition.cli:web_main",
    }
    assert scripts["omni-v1"] == "omni.channels.cli:main"


def test_installed_legacy_web_launcher_dispatches_to_workweb(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "omni.channels.web", "--help"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "OmniOperator WorkWeb" in result.stdout
    assert "--open-browser" in result.stdout


@pytest.mark.parametrize("legacy", [False, True])
def test_default_module_initializes_a_new_home_and_propagates_legacy_rejection(tmp_path, legacy):
    home = tmp_path / "instance with spaces"
    if legacy:
        home.mkdir()
        (home / "memory.db").write_bytes(b"preserve V1 data")
    result = subprocess.run(
        [sys.executable, "-m", "omni", "--home", str(home), "init"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    if legacy:
        assert result.returncode == 1 and json.loads(result.stderr)["error"] == "filesystem_error"
        assert (home / "memory.db").read_bytes() == b"preserve V1 data" and not (home / "data").exists()
    else:
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["initialized"] and (home / "data/omni.db").is_file()


def test_default_command_process_does_not_import_a_v1_runtime(tmp_path):
    script = """
import importlib,sys,tomllib
from pathlib import Path
scripts=tomllib.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))['project']['scripts']
module,attribute=scripts['omni'].split(':')
assert getattr(importlib.import_module(module),attribute)(['--home',sys.argv[2],'init'])==0
assert not any(n=='omni.bootstrap' or n.startswith(('omni.channels.','omni.memory.','omni.core.')) for n in sys.modules)
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(ROOT / "agent/pyproject.toml"), str(tmp_path / "home")],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["initialized"]


def test_default_module_starts_without_user_environment(tmp_path):
    """Service-like environments may not export USERNAME; startup must not fail."""
    home = tmp_path / "home"
    stripped = {
        key: value
        for key, value in os.environ.items()
        if key not in {"USERNAME", "USER", "LOGNAME", "USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH"}
    }
    result = subprocess.run(
        [sys.executable, "-m", "omni", "--home", str(home), "init"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
        env=stripped,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["initialized"]


def test_serve_on_a_busy_home_keeps_the_cli_json_error_contract(tmp_path):
    from omni.adapters.platform.runtime.paths import InstanceLock, InstancePaths

    home = tmp_path / "busy home"
    initialized = subprocess.run(
        [sys.executable, "-m", "omni", "--home", str(home), "init"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert initialized.returncode == 0, initialized.stderr
    lock = InstanceLock(InstancePaths.resolve(home))
    lock.acquire()
    try:
        result = subprocess.run(
            [sys.executable, "-m", "omni", "--home", str(home), "serve", "--host", "127.0.0.1", "--port", "0"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    finally:
        lock.close()
    assert result.returncode == 1, result.stderr
    assert json.loads(result.stderr)["error"] == "instance_busy"
    assert "Traceback" not in result.stderr
