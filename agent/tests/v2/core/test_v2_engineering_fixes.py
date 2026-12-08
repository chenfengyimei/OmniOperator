"""Continuation fixes: last-check acceptance, new-file patches and queue privacy/rate.

These are regression tests for the concrete defects found while running one repository
task from admission to a reviewable delivery: a final failing check was reported green,
a coding Worker's new file never reached the captured patch, and the development queue
mixed private Worker data into the owner view and computed its rate over the wrong basis.
"""

import asyncio
import hashlib
import subprocess
from pathlib import Path

import pytest

from omni.adapters.platform.runtime.workspaces import WorkerWorkspaces
from omni.domain.dev_queue import QUEUE_STATES, queue_entry, snapshot
from omni.domain.engineering_delivery import engineering_delivery


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _action(identity: str, tool: str, state: str, result: dict, **arguments) -> dict:
    return {
        "id": identity,
        "tool": tool,
        "state": state,
        "effect": "applied",
        "arguments": arguments,
        "result": {"data": result},
        "created_at": "2026-12-08T00:00:00+00:00",
        "body_pruned_at": None,
    }


def _write(version: str) -> dict:
    return _action(
        "write-1",
        "files_write",
        "ok",
        {"workspace_path": "answer.txt", "sha256": version},
        path="answer.txt",
        content="first",
    )


def _shell(identity: str, passed: bool, version: str) -> dict:
    return _action(
        identity,
        "shell_execute",
        "ok" if passed else "error",
        {"exit_code": 0 if passed else 1, "verified_files": {"answer.txt": version}},
        argv=["pytest", "-q"],
        cwd="/workspace",
        verify_paths=["answer.txt"],
    )


def test_a_failing_last_check_can_never_be_reported_as_accepted():
    version = digest("final")
    actions = [
        _write(version),
        _shell("check-1", False, version),
        _shell("check-2", True, version),
        _shell("check-3", False, version),
    ]
    delivery = engineering_delivery(actions, goal="Fix the failing check")
    assert delivery is not None
    [pair] = delivery["checks"]
    assert pair["accepted"] is False, pair
    assert pair["passing"] == "check-2" and pair["first_failure"] == "check-1"
    assert delivery["counts"]["accepted_checks"] == 0
    assert delivery["counts"]["failed_checks"] == 1
    assert delivery["state"] in {"partial", "needs_review"}
    codes = [item["code"] for item in delivery["pending"]]
    assert "check_failed" in codes
    failed_check = next(item for item in delivery["pending"] if item["code"] == "check_failed")
    assert failed_check["command"] == "pytest -q"
    assert delivery["files"][0]["verified_by"] is None


def test_a_green_last_check_still_verifies_the_final_file_version():
    version = digest("final")
    actions = [_write(version), _shell("check-1", False, version), _shell("check-2", True, version)]
    delivery = engineering_delivery(actions)
    assert delivery is not None
    [pair] = delivery["checks"]
    assert pair["accepted"] is True and pair["passing"] == "check-2"
    assert delivery["state"] == "verified"
    assert delivery["files"][0]["verified_by"]["kind"] == "command_exit_and_file_version"


def _git(repo: Path, *argv: str) -> str:
    result = subprocess.run(
        ["git", *argv],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, (argv, result.stderr)
    return result.stdout.strip()


def test_worker_patch_capture_includes_new_untracked_files(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "worker@example.test")
    _git(repo, "config", "user.name", "Worker")
    (repo / "tracked.txt").write_text("base", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "base")
    baseline = _git(repo, "rev-parse", "HEAD")

    home = tmp_path / "home"
    home.mkdir()
    workspaces = WorkerWorkspaces(home)

    async def scenario():
        prepared = await workspaces.prepare_repository("11111111-1111-4111-8111-111111111111", str(repo), baseline)
        workspace = Path(prepared["workspace"])
        (workspace / "tracked.txt").write_text("changed", encoding="utf-8")
        (workspace / "created.txt").write_text("brand new", encoding="utf-8")
        captured = await workspaces.capture_patch(str(workspace), baseline)
        assert captured["changed_files"] == ["created.txt", "tracked.txt"], captured["changed_files"]
        assert "brand new" in captured["patch"]
        assert "new file mode" in captured["patch"]
        verification = await workspaces.materialize_verification(
            "22222222-2222-4222-8222-222222222222",
            str(repo),
            baseline,
            [
                {
                    "task_key": "coding",
                    "patch": captured["patch"],
                    "patch_sha256": captured["patch_sha256"],
                }
            ],
        )
        assert verification["applied"] == ["coding"] and verification["conflicts"] == []
        copy = Path(verification["workspace"])
        assert (copy / "created.txt").read_text(encoding="utf-8") == "brand new"
        assert (copy / "tracked.txt").read_text(encoding="utf-8") == "changed"
        # The capture must not leave intent-to-add entries behind in the index.
        status = _git(workspace, "status", "--porcelain")
        assert "created.txt" in status

    asyncio.run(scenario())


def test_patch_capture_preserves_staged_deletion_and_ignores_real_index_lock(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "worker@example.test")
    _git(repo, "config", "user.name", "Worker")
    (repo / "retire.txt").write_text("retire base", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "base")
    baseline = _git(repo, "rev-parse", "HEAD")

    home = tmp_path / "home"
    home.mkdir()
    workspaces = WorkerWorkspaces(home)

    async def scenario():
        prepared = await workspaces.prepare_repository("33333333-3333-4333-8333-333333333333", str(repo), baseline)
        workspace = Path(prepared["workspace"])
        # Stage a deletion while keeping the working copy, then add a brand new file.
        _git(workspace, "rm", "--cached", "retire.txt")
        (workspace / "new.txt").write_text("brand new", encoding="utf-8")
        staged_before = _git(workspace, "diff", "--cached", "--name-status")
        tree_before = _git(workspace, "write-tree")
        assert "D\tretire.txt" in staged_before
        git_dir = Path(_git(workspace, "rev-parse", "--absolute-git-dir"))
        lock = git_dir / "index.lock"
        lock.write_text("", encoding="utf-8")
        try:
            # A private capture index exports completely even while the real index is locked.
            captured = await workspaces.capture_patch(str(workspace), baseline)
        finally:
            lock.unlink()
        assert captured["changed_files"] == ["new.txt"], captured["changed_files"]
        assert captured["truncated"] is False
        assert "brand new" in captured["patch"] and "new file mode" in captured["patch"]
        # The real index is untouched: the staged deletion survives byte-for-byte.
        assert _git(workspace, "diff", "--cached", "--name-status") == staged_before
        assert _git(workspace, "write-tree") == tree_before
        assert (workspace / "retire.txt").read_text(encoding="utf-8") == "retire base"
        # The receiver restores the new file on the original baseline.
        verification = await workspaces.materialize_verification(
            "44444444-4444-4444-8444-444444444444",
            str(repo),
            baseline,
            [{"task_key": "coding", "patch": captured["patch"], "patch_sha256": captured["patch_sha256"]}],
        )
        assert verification["applied"] == ["coding"] and verification["conflicts"] == []
        assert (Path(verification["workspace"]) / "new.txt").read_text(encoding="utf-8") == "brand new"

    asyncio.run(scenario())


def test_patch_capture_preserves_existing_staged_edit(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "worker@example.test")
    _git(repo, "config", "user.name", "Worker")
    (repo / "tracked.txt").write_text("base", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "base")
    baseline = _git(repo, "rev-parse", "HEAD")
    home = tmp_path / "home"
    home.mkdir()
    workspaces = WorkerWorkspaces(home)

    async def scenario():
        prepared = await workspaces.prepare_repository("55555555-5555-4555-8555-555555555555", str(repo), baseline)
        workspace = Path(prepared["workspace"])
        (workspace / "tracked.txt").write_text("changed", encoding="utf-8")
        (workspace / "new.txt").write_text("brand new", encoding="utf-8")
        _git(workspace, "add", "tracked.txt")
        tree_before = _git(workspace, "write-tree")
        captured = await workspaces.capture_patch(str(workspace), baseline)
        assert captured["changed_files"] == ["new.txt", "tracked.txt"]
        assert _git(workspace, "write-tree") == tree_before
        assert "tracked.txt" in _git(workspace, "diff", "--cached", "--name-only")
        assert "new.txt" not in _git(workspace, "diff", "--cached", "--name-only")

    asyncio.run(scenario())


def test_queue_rate_excludes_owner_cancellations_and_shows_its_basis():
    delivered = queue_entry({"id": "run-1", "session_id": "s1", "state": "succeeded"})
    failed = queue_entry(
        {"id": "run-2", "session_id": "s2", "state": "failed", "error_code": "budget_exceeded"},
        recovery={"reason_code": "budget_exhausted", "summary": "budget ran out", "review_required": False},
    )
    cancelled = queue_entry({"id": "run-3", "session_id": "s3", "state": "cancelled"})
    view = snapshot([delivered, failed, cancelled], accepting=True)
    metrics = view["metrics"]
    assert metrics["delivered"] == 1 and metrics["failed"] == 1
    assert metrics["eligible"] == 2
    assert metrics["delivery_rate"] == 0.5
    assert metrics["cancelled_excluded"] == 1
    assert metrics["rate_basis"] == "owner_terminal_excluding_cancelled"
    assert metrics["window_runs"] == 3
    assert set(QUEUE_STATES) <= set(view["counts"])


@pytest.mark.parametrize("state", ["running", "failed", "succeeded"])
def test_json_snapshot_is_serializable(state):
    entry = queue_entry({"id": "run-1", "session_id": "s1", "state": state})
    import json

    json.dumps(snapshot([entry], accepting=False), ensure_ascii=False)
