"""Host/deployment identity labels survive service-like environments without user variables."""

from __future__ import annotations

import getpass
import os

import pytest

from omni.adapters.platform.services import deployment_files
from omni.composition.features import isolation


def _unavailable(*_args: object, **_kwargs: object) -> str:
    raise ImportError("No module named 'pwd'")


@pytest.fixture()
def stripped_user_environment(monkeypatch):
    for name in ("USERNAME", "USER", "LOGNAME", "USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_host_identity_prefers_the_process_environment(monkeypatch):
    monkeypatch.setenv("USERNAME", "owner-from-env")
    assert isolation.host_identity() == "owner-from-env"


def test_host_identity_falls_back_when_getuser_is_unavailable(stripped_user_environment):
    stripped_user_environment.setattr(isolation.getpass, "getuser", _unavailable)
    assert isolation.host_identity() == "unknown"


@pytest.mark.skipif(os.name != "nt", reason="Windows deployment principal reads the process token")
def test_deployment_principal_survives_stripped_user_environment(stripped_user_environment):
    stripped_user_environment.setattr(deployment_files.getpass, "getuser", _unavailable)
    principal = deployment_files._principal()
    assert principal["name"] == "unknown"
    assert principal["id"]
    assert principal["home"]


def test_real_getuser_type_is_unchanged():
    """Guard against silently shadowing the standard module the fixes rely on."""
    assert getpass.getuser is not _unavailable
