"""DEV-05 multi-Agent repository split: isolated copies, patch candidates and verification.

Two coding Workers edit the same repository baseline in separate platform-created linked
worktrees, a verification Worker receives the pending patches in its own read-only copy,
and the Router delivers once from the original main conversation. Intersecting patches stay
independent candidates (never merged); a revised goal reuses accepted work and only redoes
the affected tasks.
"""

import hashlib
import json
import os
import re
import subprocess
import time

from fastapi.testclient import TestClient

from omni.adapters.persistence.sqlite_access import sqlite_connection
from omni.composition.http import http_app
from omni.domain.background_review import REVIEW_PROMPT
from omni.domain.contracts import Invocation, ModelReply

TERMINAL = {"succeeded", "failed", "cancelled", "interrupted"}


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _git(cwd, *args):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={
            **os.environ,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_AUTHOR_NAME": "Omni Test",
            "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Omni Test",
            "GIT_COMMITTER_EMAIL": "test@example.invalid",
        },
    )


def _init_repository(path):
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    (path / "src").mkdir()
    (path / "src" / "a.txt").write_text("alpha base", encoding="utf-8")
    (path / "docs").mkdir()
    (path / "docs" / "b.md").write_text("beta base", encoding="utf-8")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "base")
    return _git(path, "rev-parse", "HEAD").stdout.strip()


def _authorize(client, home):
    client.headers["Authorization"] = "Bearer " + (home / "run/owner.token").read_text(encoding="utf-8")
    return client.get("/api/v1/agents").json()["items"][0]["id"]


def _base_url(client, agent):
    base = f"/api/v1/agents/{agent}"
    settings = client.get(base + "/settings").json()
    url = base + "/configurations/" + settings["value"]["model_profile_id"]
    profile = client.get(url).json()
    response = client.put(
        url,
        json={
            "name": profile["name"],
            "enabled": True,
            "revision": profile["revision"],
            "value": {**profile["value"], "model": "fixture"},
        },
    )
    assert response.status_code == 200, response.text
    return base


def _set_workspace(client, base, workspace):
    settings = client.get(base + "/settings").json()
    response = client.put(
        base + "/settings",
        json={"revision": settings["revision"], "value": {**settings["value"], "workspace": str(workspace)}},
    )
    assert response.status_code == 200, response.text


def _select_main(client, base):
    selection = client.put(base + "/omniweave/main-session", json={"session_id": None})
    assert selection.status_code == 200, selection.text
    return selection.json()["session_id"]


def _ticket_url(base, receipt):
    return base + f"/omniweave/sessions/{receipt['session_id']}/tickets"


def _rows(home, query, args=()):
    with sqlite_connection(home / "data/omni.db") as connection:
        return connection.execute(query, args).fetchall()


def _worker_payload(messages):
    for row in reversed(messages):
        if row.get("role") != "user":
            continue
        text = str(row.get("content") or "")
        if not text.startswith("OmniWeave Worker."):
            continue
        split = text.find("\n")
        if split < 0:
            continue
        try:
            value, _ = json.JSONDecoder().raw_decode(text[split + 1 :])
        except ValueError:
            continue
        return value if isinstance(value, dict) else None
    return None


class SplitModel:
    """Router plans; Workers edit their private copies; Verification inspects its patched copy."""

    def __init__(self, baseline):
        self.baseline = baseline
        self.plans = {}
        self.edits = {}
        self.verification_steps = [
            ("read-pending", "files_read", {"path": ".owa-pending.json"}),
            ("diff", "repo_diff", {"base": baseline}),
            ("read-alpha", "files_read", {"path": "src/a.txt"}),
            ("read-beta", "files_read", {"path": "docs/b.md"}),
        ]

    def plan_for(self, text):
        for request, plan in self.plans.items():
            if request in text:
                return plan
        raise AssertionError(f"unexpected owner request: {text}")

    async def complete(self, messages, tools, settings):
        if messages[0]["content"] == REVIEW_PROMPT:
            return ModelReply("No reusable procedure in this test turn", cost_micro=0)
        payload = _worker_payload(messages)
        last = messages[-1]
        if payload is not None:
            goal = str(payload.get("goal") or "")
            results = [row["content"] for row in messages if row.get("role") == "tool"]
            if goal == "verify patches":
                if len(results) < len(self.verification_steps):
                    name, tool, arguments = self.verification_steps[len(results)]
                    return ModelReply("Check", (Invocation(name, tool, arguments),), cost_micro=0)
                return ModelReply("Independent patch checks recorded", cost_micro=0)
            if goal in self.edits:
                split = self.edits[goal]
                if not results:
                    return ModelReply(
                        "Edit",
                        (
                            Invocation(
                                "edit",
                                "files_write",
                                {
                                    "path": split["path"],
                                    "content": split["content"],
                                    "expected_sha256": split["expected"],
                                },
                            ),
                        ),
                        cost_micro=0,
                    )
                if len(results) == 1:
                    return ModelReply(
                        "Read back",
                        (Invocation("read-back", "files_read", {"path": split["path"]}),),
                        cost_micro=0,
                    )
                return ModelReply(f"{goal} finished on the private copy", cost_micro=0)
            raise AssertionError(f"unexpected Worker goal: {goal}")
        text = ""
        for row in reversed(messages):
            if row.get("role") != "user":
                continue
            content = str(row.get("content") or "")
            if content.startswith("Runtime context update"):
                continue
            text = content
            break
        plan = self.plan_for(text)
        if last.get("role") == "tool":
            return ModelReply("Plan queued in the main conversation", cost_micro=0)
        return ModelReply("Plan", (Invocation("plan", "owa_plan", {"tasks": plan}),), cost_micro=0)


def _approve_pending(client, base):
    for item in client.get(base + "/approvals").json()["items"]:
        if item.get("state", "pending") != "pending":
            continue
        response = client.post(
            base + f"/approvals/{item['id']}",
            json={"allowed": True, "policy_revision": item["policy_revision"]},
        )
        assert response.status_code == 200, response.text


def _wait_states(client, base, receipt, expected, *, approve=True, timeout=120):
    deadline = time.monotonic() + timeout
    view = None
    while time.monotonic() < deadline:
        if approve:
            _approve_pending(client, base)
        view = client.get(_ticket_url(base, receipt), params={"run_id": receipt["run_id"]}).json()
        states = {task["key"]: task["state"] for task in view["tasks"]}
        if states == expected:
            return view
        if all(state in TERMINAL for state in states.values()) and len(states) == len(expected):
            return view
        time.sleep(0.05)
    raise AssertionError(view)


def _wait_delivery(client, base, session_id, version, fragment="已完成"):
    prefix = f"OmniWeave 交付 · 第 {version} 版 · {fragment}"
    items = []
    for _ in range(4000):
        items = client.get(base + f"/sessions/{session_id}/messages").json()["items"]
        for row in items:
            if row["role"] == "assistant" and row["content"].startswith(prefix):
                return row
        time.sleep(0.05)
    raise AssertionError(items)


def _evidence(home, version):
    rows = _rows(
        home,
        "SELECT d.evidence FROM owa_deliveries d JOIN owa_tickets t ON t.id = d.ticket_id WHERE t.goal_version = ?",
        (version,),
    )
    assert rows, rows
    value = rows[0][0]
    return value if isinstance(value, dict) else json.loads(value)


def _worktree_paths(home):
    return [path for path in (home / "owa-workspaces").iterdir() if path.is_dir()]


def test_engineering_split_isolated_copies_patch_candidates_and_verification(tmp_path):
    workspace = tmp_path / "repo"
    baseline = _init_repository(workspace)
    model = SplitModel(baseline)
    model.plans["Engineering split"] = [
        {
            "key": "alpha",
            "goal": "edit alpha",
            "profile": "coding",
            "repo": {"base": baseline},
            "tools": ["files_read", "files_write", "repo_status", "repo_diff"],
            "max_calls": 6,
        },
        {
            "key": "beta",
            "goal": "edit beta",
            "profile": "coding",
            "repo": {"base": baseline},
            "tools": ["files_read", "files_write", "repo_status", "repo_diff"],
            "max_calls": 6,
        },
        {
            "key": "verification",
            "goal": "verify patches",
            "profile": "verification",
            "depends_on": ["alpha", "beta"],
            "verifies": ["alpha", "beta"],
            "context": json.dumps({"baseline": baseline}),
            "tools": ["files_read", "repo_status", "repo_diff"],
            "max_calls": 6,
        },
    ]
    model.edits["edit alpha"] = {"path": "src/a.txt", "content": "alpha changed", "expected": _sha("alpha base")}
    model.edits["edit beta"] = {"path": "docs/b.md", "content": "beta changed", "expected": _sha("beta base")}

    home = tmp_path / "home"
    with TestClient(http_app(home, model=model, omniweave_mode="dispatch")) as client:
        agent = _authorize(client, home)
        base = _base_url(client, agent)
        _set_workspace(client, base, workspace)
        session_id = _select_main(client, base)
        accepted = client.post(
            base + "/turns", json={"key": "split", "session_id": session_id, "message": "Engineering split"}
        )
        assert accepted.status_code == 202, accepted.text
        receipt = accepted.json()
        expected = {"alpha": "succeeded", "beta": "succeeded", "verification": "succeeded"}
        view = _wait_states(client, base, receipt, expected)
        assert {task["key"]: task["state"] for task in view["tasks"]} == expected

        # The owner repository was never modified by the Workers.
        assert (workspace / "src" / "a.txt").read_text(encoding="utf-8") == "alpha base"
        assert (workspace / "docs" / "b.md").read_text(encoding="utf-8") == "beta base"

        worktrees = _worktree_paths(home)
        assert len(worktrees) == 3
        for path in worktrees:
            assert _git(path, "rev-parse", "HEAD").stdout.strip() == baseline

        task_rows = _rows(home, "SELECT t.task_key, t.run_id FROM owa_tasks t")
        assert {row[0] for row in task_rows} == {"alpha", "beta", "verification"}
        run_ids = {str(row[1]) for row in task_rows}
        assert all(re.fullmatch(r"[0-9a-f-]{36}", run_id) for run_id in run_ids)
        assert str(workspace) not in "".join(run_ids)

        # Patch facts are durable per task; the verification copy applied both candidates.
        bindings = _rows(
            home,
            "SELECT t.task_key, w.mode, w.status, w.baseline, w.patch_sha256, w.changed_files, w.detail "
            "FROM owa_task_workspaces w JOIN owa_tasks t ON t.id = w.task_id ORDER BY t.task_key",
        )
        by_key = {row[0]: row for row in bindings}
        assert set(by_key) == {"alpha", "beta", "verification"}
        for key, path in (("alpha", "src/a.txt"), ("beta", "docs/b.md")):
            row = by_key[key]
            assert (row[1], row[2], row[3]) == ("isolated", "captured", baseline)
            assert re.fullmatch(r"[0-9a-f]{64}", row[4])
            changed = row[5] if isinstance(row[5], list) else json.loads(row[5])
            assert changed == [path]
        verify = by_key["verification"]
        assert (verify[1], verify[2], verify[3]) == ("verify", "prepared", baseline)
        verify_detail = verify[6] if isinstance(verify[6], dict) else json.loads(verify[6])
        assert verify_detail["applied"] == ["alpha", "beta"]
        assert verify_detail["conflicts"] == []
        verification_copy = (
            home
            / "owa-workspaces"
            / str(_rows(home, "SELECT run_id FROM owa_tasks WHERE task_key = 'verification'")[0][0])
        )
        assert (verification_copy / "src" / "a.txt").read_text(encoding="utf-8") == "alpha changed"
        assert (verification_copy / "docs" / "b.md").read_text(encoding="utf-8") == "beta changed"
        pending = json.loads((verification_copy / ".owa-pending.json").read_text(encoding="utf-8"))
        assert pending["applied"] == ["alpha", "beta"]

        # The public Ticket projection exposes bounded repository facts, not host paths.
        projected = {task["key"]: task for task in view["tasks"]}
        assert projected["alpha"]["repository"]["status"] == "captured"
        assert projected["alpha"]["repository"]["changed_files"] == ["src/a.txt"]
        assert "workspace" not in projected["alpha"]["repository"]
        assert projected["verification"]["repository"]["applied"] == ["alpha", "beta"]

        delivery = _wait_delivery(client, base, session_id, 1)
        assert "工程补丁候选" in delivery["content"]
        assert "已独立核验" in delivery["content"]
        evidence = _evidence(home, 1)
        assert evidence["outcome"] == "completed"
        assert [item["task_key"] for item in evidence["patches"]] == ["alpha", "beta"]
        assert sorted(item["baseline"] for item in evidence["patches"]) == [baseline, baseline]
        for item in evidence["patches"]:
            assert item["verified_by"] == ["verification"]
            assert item["run_id"] in run_ids
            assert re.fullmatch(r"[0-9a-f]{64}", item["patch_sha256"])
        assert evidence["conflicts"] == []
        assert evidence["owner_decisions"] == []

        # The delivered message links the current patch candidates for the owner panel.
        linked = delivery["omniweave_delivery"]
        assert [item["task_key"] for item in linked["patches"]] == ["alpha", "beta"]
        assert linked["owner_decisions"] == []


def test_intersecting_patches_stay_independent_candidates(tmp_path):
    workspace = tmp_path / "repo"
    baseline = _init_repository(workspace)
    model = SplitModel(baseline)
    model.plans["Conflict split"] = [
        {
            "key": "alpha",
            "goal": "edit alpha",
            "profile": "coding",
            "repo": {"base": baseline},
            "tools": ["files_read", "files_write", "repo_status", "repo_diff"],
            "max_calls": 6,
        },
        {
            "key": "beta",
            "goal": "edit beta",
            "profile": "coding",
            "repo": {"base": baseline},
            "tools": ["files_read", "files_write", "repo_status", "repo_diff"],
            "max_calls": 6,
        },
        {
            "key": "verification",
            "goal": "verify patches",
            "profile": "verification",
            "depends_on": ["alpha", "beta"],
            "verifies": ["alpha", "beta"],
            "context": json.dumps({"baseline": baseline}),
            "tools": ["files_read", "repo_status", "repo_diff"],
            "max_calls": 6,
        },
    ]
    model.edits["edit alpha"] = {"path": "src/a.txt", "content": "alpha v1", "expected": _sha("alpha base")}
    model.edits["edit beta"] = {"path": "src/a.txt", "content": "beta v1", "expected": _sha("alpha base")}

    home = tmp_path / "home"
    with TestClient(http_app(home, model=model, omniweave_mode="dispatch")) as client:
        agent = _authorize(client, home)
        base = _base_url(client, agent)
        _set_workspace(client, base, workspace)
        session_id = _select_main(client, base)
        receipt = client.post(
            base + "/turns", json={"key": "conflict", "session_id": session_id, "message": "Conflict split"}
        ).json()
        view = _wait_states(
            client, base, receipt, {"alpha": "succeeded", "beta": "succeeded", "verification": "succeeded"}
        )
        assert {task["key"]: task["state"] for task in view["tasks"]} == {
            "alpha": "succeeded",
            "beta": "succeeded",
            "verification": "succeeded",
        }
        # The owner repository keeps its original content: intersecting patches are not
        # merged into each other or applied over the shared baseline.
        assert (workspace / "src" / "a.txt").read_text(encoding="utf-8") == "alpha base"

        bindings = _rows(
            home,
            "SELECT t.task_key, w.status, w.patch_sha256, w.detail FROM owa_task_workspaces w "
            "JOIN owa_tasks t ON t.id = w.task_id ORDER BY t.task_key",
        )
        by_key = {row[0]: row for row in bindings}
        assert by_key["alpha"][1] == by_key["beta"][1] == "captured"
        assert by_key["alpha"][2] != by_key["beta"][2]
        verify_detail = (
            by_key["verification"][3]
            if isinstance(by_key["verification"][3], dict)
            else json.loads(by_key["verification"][3])
        )
        assert len(verify_detail["applied"]) == 1
        [conflict] = verify_detail["conflicts"]
        assert conflict["task_key"] in {"alpha", "beta"}
        assert conflict["reason"] == "patch_conflict"

        delivery = _wait_delivery(client, base, session_id, 1, fragment="部分完成")
        assert "冲突路径" in delivery["content"]
        assert "保留为独立候选" in delivery["content"]
        evidence = _evidence(home, 1)
        assert evidence["outcome"] == "partial"
        assert {item["task_key"] for item in evidence["patches"]} == {"alpha", "beta"}
        assert len(evidence["patches"]) == 2
        [path_conflict] = evidence["conflicts"]
        assert path_conflict["path"] == "src/a.txt"
        assert path_conflict["baseline"] == baseline
        assert sorted(path_conflict["candidates"]) == ["alpha", "beta"]
        assert all(item["conflict"] is True for item in evidence["patches"])
        assert any(item["kind"] == "resolve_intersecting_patches" for item in evidence["owner_decisions"])
        assert any(item["kind"] == "verify_pending_patch" for item in evidence["owner_decisions"])
        # Both candidates remain traceable to their source runs even though one lost the copy.
        for item in evidence["patches"]:
            assert re.fullmatch(r"[0-9a-f]{64}", item["patch_sha256"])
            assert item["run_id"]


def test_goal_revision_reuses_accepted_patch_and_redelivers_once(tmp_path):
    workspace = tmp_path / "repo"
    baseline = _init_repository(workspace)
    model = SplitModel(baseline)
    model.plans["Engineering split"] = [
        {
            "key": "alpha",
            "goal": "edit alpha",
            "profile": "coding",
            "repo": {"base": baseline},
            "tools": ["files_read", "files_write", "repo_status", "repo_diff"],
            "max_calls": 6,
        },
        {
            "key": "beta",
            "goal": "edit beta",
            "profile": "coding",
            "repo": {"base": baseline},
            "tools": ["files_read", "files_write", "repo_status", "repo_diff"],
            "max_calls": 6,
        },
        {
            "key": "verification",
            "goal": "verify patches",
            "profile": "verification",
            "depends_on": ["alpha", "beta"],
            "verifies": ["alpha", "beta"],
            "context": json.dumps({"baseline": baseline}),
            "tools": ["files_read", "repo_status", "repo_diff"],
            "max_calls": 6,
        },
    ]
    model.plans["Engineering follow-up"] = [
        {"key": "alpha", "goal": "edit alpha", "profile": "coding", "reuse": {"task_key": "alpha", "goal_version": 1}},
        {
            "key": "beta",
            "goal": "edit beta again",
            "profile": "coding",
            "repo": {"base": baseline},
            "tools": ["files_read", "files_write", "repo_status", "repo_diff"],
            "max_calls": 6,
        },
        {
            "key": "verification",
            "goal": "verify patches",
            "profile": "verification",
            "depends_on": ["beta"],
            "verifies": ["beta"],
            "context": json.dumps({"baseline": baseline}),
            "tools": ["files_read", "repo_status", "repo_diff"],
            "max_calls": 6,
        },
    ]
    model.edits["edit alpha"] = {"path": "src/a.txt", "content": "alpha changed", "expected": _sha("alpha base")}
    model.edits["edit beta"] = {"path": "docs/b.md", "content": "beta changed", "expected": _sha("beta base")}
    model.edits["edit beta again"] = {"path": "docs/b.md", "content": "beta again", "expected": _sha("beta base")}

    home = tmp_path / "home"
    with TestClient(http_app(home, model=model, omniweave_mode="dispatch")) as client:
        agent = _authorize(client, home)
        base = _base_url(client, agent)
        _set_workspace(client, base, workspace)
        session_id = _select_main(client, base)
        first = client.post(
            base + "/turns", json={"key": "split", "session_id": session_id, "message": "Engineering split"}
        ).json()
        view = _wait_states(
            client, base, first, {"alpha": "succeeded", "beta": "succeeded", "verification": "succeeded"}
        )
        _wait_delivery(client, base, session_id, 1)
        ticket_id = view["ticket_id"]
        first_evidence = _evidence(home, 1)
        first_patch = next(item for item in first_evidence["patches"] if item["task_key"] == "alpha")
        first_beta = next(item for item in first_evidence["patches"] if item["task_key"] == "beta")
        task_count = _rows(home, "SELECT count(*) FROM owa_tasks")[0][0]
        assert task_count == 3

    # Restart the instance: accepted evidence and the binding survive, and the revision
    # only redoes the affected coding task plus its verification.
    with TestClient(http_app(home, model=model, omniweave_mode="dispatch")) as client:
        agent = _authorize(client, home)
        base = _base_url(client, agent)
        accepted = client.post(
            base + "/turns",
            json={
                "key": "follow-up",
                "session_id": session_id,
                "message": "Engineering follow-up",
                "goal_update": {"ticket_id": ticket_id, "expected_goal_version": 1},
            },
        )
        assert accepted.status_code == 202, accepted.text
        revised = accepted.json()
        view2 = _wait_states(
            client,
            base,
            revised,
            {
                "alpha": "succeeded",
                "beta": "succeeded",
                "verification": "succeeded",
            },
        )
        assert view2["goal_version"] == 2
        delivery = _wait_delivery(client, base, session_id, 2)
        assert "沿用第 1 版核验" in delivery["content"]
        reuse = _rows(home, "SELECT task_key, source_goal_version FROM owa_task_reuse")
        assert dict(reuse) == {"alpha": 1}
        # Only the affected coding task and its verification were newly planned.
        assert _rows(home, "SELECT count(*) FROM owa_tasks")[0][0] == 5
        second = _evidence(home, 2)
        assert second["outcome"] == "completed"
        alpha = next(item for item in second["patches"] if item["task_key"] == "alpha")
        beta = next(item for item in second["patches"] if item["task_key"] == "beta")
        assert alpha["reused_verification"] == 1
        assert alpha["patch_sha256"] == first_patch["patch_sha256"]
        assert beta["verified_by"] == ["verification"]
        assert beta["patch_sha256"] != first_beta["patch_sha256"]
        assert second["owner_decisions"] == []
        # Both delivery records stay queryable by source; the old one was not overwritten.
        stored = _rows(
            home,
            "SELECT t.goal_version, d.evidence FROM owa_deliveries d JOIN owa_tickets t ON t.id = d.ticket_id "
            "ORDER BY t.goal_version",
        )
        assert [row[0] for row in stored] == [1, 2]
        assert {task["task_key"] for task in first_evidence["patches"]} == {"alpha", "beta"}
