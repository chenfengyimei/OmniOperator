"""DEV-03 engineering plans: persistent goal revision, acceptance criteria and next action.

The domain tests cover validation/dependency/stale rules, failure diagnostics and recovery
advice. The end-to-end tests drive the real control tool through the normal agent loop, then
check the same plan projection on the Run detail and the owner read-only HTTP entry.
"""

import asyncio
import hashlib

import pytest
from omni_test_support.v2.execution import configure as configure
from omni_test_support.v2.execution import open_instance as open_instance

from omni.composition.http import http_app
from omni.domain.contracts import Invocation, ModelReply
from omni.domain.routing import POLICY_DEFAULT
from omni.domain.task_plan import (
    apply_items,
    classify_failure,
    failure_digest,
    normalize_goal,
    normalize_items,
    notice,
    plan_status,
    recovery_advice,
)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def item(identity, *, status="pending", title=None, **extra):
    return {"id": identity, "title": title or identity.replace("_", " "), "status": status, **extra}


# --------------------------------------------------------------------------- domain rules


def test_plan_items_accept_acceptance_dependencies_budget_and_deadline():
    items = normalize_items(
        [
            item("locate", status="completed", acceptance=["file path confirmed"]),
            item(
                "fix",
                status="in_progress",
                acceptance=["check exits 0", "final version bound"],
                depends_on=["locate"],
                next_action="edit src/a.py then run the check",
                budget_micro=500_000,
                deadline="2026-12-08T12:00:00Z",
                goal_revision=2,
                reuse=[{"kind": "check", "id": "check-1", "version": "a" * 64}],
            ),
            item("verify", depends_on=["fix"]),
        ]
    )
    assert [entry["id"] for entry in items] == ["locate", "fix", "verify"]
    assert items[1]["acceptance"] == ["check exits 0", "final version bound"]
    assert items[1]["depends_on"] == ["locate"]
    assert items[1]["budget_micro"] == 500_000
    assert items[1]["reuse"][0]["kind"] == "check"
    assert normalize_goal("  Fix the check  ") == "Fix the check"


@pytest.mark.parametrize(
    "proposed",
    [
        [item("a"), item("a")],  # duplicate ids
        [item("a", depends_on=["missing"])],  # unknown dependency
        [item("a", depends_on=["b"]), item("b", depends_on=["a"])],  # cycle
        [item("a", deadline="tomorrow")],  # malformed deadline
        [item("a", status="done")],  # unknown status
        [{"id": "a"}],  # missing title
        [item("a", acceptance=["x" * 501])],  # oversized criterion
        [item("a", budget_micro=-1)],
        [item("a", depends_on=["a"])],  # self dependency
        "not-a-list",
    ],
)
def test_invalid_plans_are_rejected(proposed):
    with pytest.raises(Exception):
        normalize_items(proposed)


def test_dependency_completion_and_goal_revision_drive_the_next_action():
    items = normalize_items(
        [
            item("locate", status="completed"),
            item("fix", status="pending", depends_on=["locate"], goal_revision=2, next_action="edit the file"),
            item("verify", status="pending", depends_on=["fix"]),
            item("docs", status="pending", goal_revision=1),
        ]
    )
    status = plan_status(items, goal_revision=2)
    assert status["next_action"]["id"] == "fix"
    assert status["next_action"]["next_action"] == "edit the file"
    reasons = {row["id"]: row["reason"] for row in status["items"]}
    assert reasons["verify"] == "dependency_pending"
    assert reasons["docs"] == "goal_revised"
    assert status["counts"]["stale"] == 1
    assert status["counts"]["completed"] == 1
    # A newer goal revision makes older items stale and excludes them from the next action.
    revised = plan_status(items, goal_revision=3)
    revised_reasons = {row["id"]: row["reason"] for row in revised["items"]}
    assert revised_reasons["fix"] == "goal_revised"
    assert revised_reasons["verify"] == "dependency_pending"
    assert revised["next_action"] is None
    assert revised["counts"]["stale"] == 2


def test_deadline_and_budget_shortage_block_starting_an_item():
    items = normalize_items(
        [
            item("a", status="in_progress", deadline="2026-12-08T00:00:00Z", budget_micro=900),
            item("b", status="pending", deadline="2026-12-09T00:00:00Z", budget_micro=100),
        ]
    )
    now = "2026-12-05T00:00:00Z"
    budget_short = plan_status(items, goal_revision=1, now=now, remaining_budget_micro=500)
    reasons = {row["id"]: row["reason"] for row in budget_short["items"]}
    assert reasons["a"] == "budget_insufficient"
    assert reasons["b"] == ""
    assert budget_short["next_action"]["id"] == "b"
    overdue = plan_status(items, goal_revision=1, now="2026-12-10T00:00:00Z")
    overdue_reasons = {row["id"]: row["reason"] for row in overdue["items"]}
    assert overdue_reasons == {"a": "deadline_passed", "b": "deadline_passed"}
    assert overdue["next_action"] is None
    assert overdue["counts"]["overdue"] == 2


def test_merge_preserves_unmentioned_items_and_validates_the_result():
    current = normalize_items([item("a"), item("b")])
    merged = apply_items(current, [{"id": "a", "title": "A revised", "status": "completed"}], merge=True)
    assert [(entry["id"], entry["status"]) for entry in merged] == [("a", "completed"), ("b", "pending")]
    replaced = apply_items(current, [item("c")], merge=False)
    assert [entry["id"] for entry in replaced] == ["c"]


def test_notice_is_bounded_and_carries_goal_next_action_and_verified_evidence():
    plan = {
        "revision": 3,
        "goal_revision": 2,
        "goal": "Fix the failing check",
        "items": normalize_items(
            [item("fix", status="in_progress", acceptance=["check exits 0"], next_action="edit file")]
        ),
    }
    delivery = {
        "files": [{"path": "answer.txt", "version": digest("fixed"), "verified_by": {"kind": "file_readback"}}],
        "checks": [{"command": "pytest -q", "accepted": True}],
        "pending": [{"code": "file_unverified"}],
    }
    text = notice(plan, goal_text="Fix the failing check", delivery=delivery)
    assert len(text) < 6500
    assert "Fix the failing check" in text
    assert "edit file" in text
    assert "answer.txt" in text and "pytest -q" in text
    assert "file_unverified" in text


def test_failure_digest_extracts_failing_tests_files_and_classification():
    text = (
        "exit code 1\n"
        "FAILED tests/v2/core/test_x.py::test_red - assert 1 == 2\n"
        "ERROR tests/v2/core/test_y.py::test_setup - RuntimeError\n"
        "Traceback (most recent call last):\n"
        '  File "src/omni/engine.py", line 42, in run\n'
        "AssertionError: boom\n"
    )
    parsed = failure_digest(tool="shell_execute", state="error", effect="applied", exit_code=1, text=text)
    assert parsed["kind"] == "test_failed"
    assert "tests/v2/core/test_x.py::test_red" in parsed["nodeids"]
    assert "tests/v2/core/test_y.py::test_setup" in parsed["nodeids"]
    assert "src/omni/engine.py" in parsed["files"]
    assert parsed["exit_code"] == 1
    assert parsed["retryable_before_dispatch"] is False
    assert classify_failure(state="error", effect="none", error_code="command_unavailable") == "tool_unavailable"
    assert classify_failure(state="unknown", effect="unknown") == "unknown_effect"
    assert classify_failure(state="error", effect="applied", exit_code=2, text="boom") == "command_failed"
    assert classify_failure(state="denied", effect="none") == "denied"


def test_recovery_advice_names_reason_and_next_actions():
    advice = recovery_advice("action_outcome_unknown")
    assert advice["reason_code"] == "unknown_effect" and advice["review_required"] is True
    assert advice["next_actions"]
    timeout = recovery_advice("command_timeout")
    assert timeout["reason_code"] == "timeout_unknown"
    no_progress = recovery_advice("repeated_no_progress")
    assert no_progress["reason_code"] == "no_progress" and no_progress["review_required"] is False
    interrupted = recovery_advice("", {"decision": "review", "reason": "tool_boundary_unconfirmed"})
    assert interrupted["reason_code"] == "unknown_effect" and interrupted["review_required"] is True
    delivery = {"pending": [{"code": "check_failed"}]}
    assert recovery_advice("", None, delivery)["missing_evidence"] == ["check_failed"]


# ----------------------------------------------------------------------- end-to-end plan


class PlanModel:
    """Write a plan, read it, then attempt a stale revision update."""

    def __init__(self):
        self.stage = 0
        self.last_tool = ""
        self.tool_texts = []

    async def complete(self, messages, tools, settings):
        tool_rows = [row for row in messages if row.get("role") == "tool"]
        self.tool_texts = [str(row.get("content")) for row in tool_rows]
        if self.stage == 0:
            self.stage = 1
            return ModelReply(
                "",
                (
                    Invocation(
                        "plan-write",
                        "task_plan",
                        {
                            "revision": 0,
                            "goal_revision": 1,
                            "goal": "Fix the failing check and verify the final file",
                            "items": [
                                {"id": "locate", "title": "Locate failing check", "status": "completed"},
                                {
                                    "id": "fix",
                                    "title": "Repair source",
                                    "status": "in_progress",
                                    "acceptance": ["same check exits 0", "final file version bound"],
                                    "depends_on": ["locate"],
                                    "next_action": "edit src/a.py then run pytest",
                                    "budget_micro": 100000,
                                    "goal_revision": 1,
                                },
                                {"id": "verify", "title": "Verify", "status": "pending", "depends_on": ["fix"]},
                            ],
                        },
                    ),
                ),
                cost_micro=0,
            )
        if self.stage == 1:
            self.stage = 2
            return ModelReply("", (Invocation("plan-read", "task_plan", {}),), cost_micro=0)
        if self.stage == 2:
            self.stage = 3
            # Stale revision: the plan is now revision 1.
            return ModelReply(
                "",
                (
                    Invocation(
                        "plan-stale",
                        "task_plan",
                        {"revision": 0, "goal_revision": 2, "goal": "Revised goal"},
                    ),
                ),
                cost_micro=0,
            )
        return ModelReply("Planned.", cost_micro=0)


async def kernel_policy(instance, agent, **kernel):
    await instance.routing.save(agent, {**POLICY_DEFAULT, "kernel": {"background_learning": False, **kernel}}, 0)


async def workspace(instance, agent, path, **updates):
    path.mkdir(exist_ok=True)
    app = instance.application
    current = await app.settings(agent)
    await app.save_settings(agent, {**current["value"], "workspace": str(path), **updates}, current["revision"])


async def settle_turn(app, agent, run):
    while True:
        row = await app.get_run(agent, run)
        if row["state"] in {"succeeded", "failed", "interrupted"}:
            return row
        for approval in await app.approvals(agent):
            await app.approve(agent, approval["id"], True, approval["policy_revision"])
        await asyncio.sleep(0.02)


def test_plan_tool_persists_revision_and_run_detail_shows_next_action(tmp_path):
    async def scenario():
        model = PlanModel()
        instance = await open_instance(tmp_path / "home", model=model)
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, tmp_path / "workspace", max_steps=8)
            await kernel_policy(instance, agent)
            turn = await app.submit_turn(agent, None, "plan", "Fix the failing check and verify", mode="agent")
            final = await settle_turn(app, agent, turn["run_id"])
            assert final["state"] == "succeeded", final
            plan = final["plan"]
            assert plan["revision"] == 1 and plan["goal_revision"] == 1
            assert plan["goal"] == "Fix the failing check and verify the final file"
            assert plan["next_action"]["id"] == "fix"
            assert plan["next_action"]["next_action"] == "edit src/a.py then run pytest"
            assert plan["counts"]["completed"] == 1 and plan["counts"]["in_progress"] == 1
            assert {"id": "verify", "reason": "dependency_pending"} in plan["blocked"]
            # The stale-revision update was refused by the control tool, not silently applied.
            assert any("Read the current task plan" in text for text in model.tool_texts), model.tool_texts
            assert any('"revision": 1' in text for text in model.tool_texts), model.tool_texts
            session = (await app.query("sessions", agent))[0]["id"]
            status = await app.session_task_plan(agent, session)
            assert status["status"]["next_action"]["id"] == "fix"
            assert status["status"]["counts"]["pending"] == 1
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_owner_http_reads_the_plan_and_has_no_write_route(tmp_path):
    from fastapi.testclient import TestClient

    class HttpPlanModel:
        def __init__(self):
            self.done = False

        async def complete(self, messages, tools, settings):
            if not self.done:
                self.done = True
                return ModelReply(
                    "",
                    (
                        Invocation(
                            "plan-write",
                            "task_plan",
                            {
                                "revision": 0,
                                "goal": "Ship the fix",
                                "items": [{"id": "fix", "title": "Repair", "status": "in_progress"}],
                            },
                        ),
                    ),
                    cost_micro=0,
                )
            return ModelReply("planned", cost_micro=0)

    with TestClient(http_app(tmp_path, model=HttpPlanModel())) as client:
        token = (tmp_path / "run/owner.token").read_text()
        client.headers["Authorization"] = "Bearer " + token
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        base = f"/api/v1/agents/{agent}"
        settings = client.get(base + "/settings").json()
        profile_id = settings["value"]["model_profile_id"]
        profile = client.get(base + "/configurations/" + profile_id).json()
        assert (
            client.put(
                base + "/configurations/" + profile_id,
                json={
                    "name": profile["name"],
                    "enabled": True,
                    "revision": profile["revision"],
                    "value": {**profile["value"], "model": "fake"},
                },
            ).status_code
            == 200
        )
        work = tmp_path / "workspace"
        work.mkdir()
        payload = {
            "revision": settings["revision"],
            "value": {**settings["value"], "workspace": str(work), "max_steps": 6},
        }
        assert client.put(base + "/settings", json=payload).status_code == 200
        receipt = client.post(base + "/turns", json={"key": "plan-http", "message": "Ship the fix"}).json()
        run = {}
        for _ in range(400):
            run = client.get(base + "/runs/" + receipt["run_id"]).json()
            if run["state"] in {"succeeded", "failed", "interrupted"}:
                break
            for approval in client.get(base + "/approvals").json()["items"]:
                client.post(
                    base + "/approvals/" + approval["id"],
                    json={"allowed": True, "policy_revision": approval["policy_revision"]},
                )
            import time

            time.sleep(0.02)
        assert run["state"] == "succeeded", run
        assert run["plan"]["next_action"]["id"] == "fix", run.get("plan")
        sessions = client.get(base + "/sessions").json()["items"]
        plan = client.get(base + f"/sessions/{sessions[0]['id']}/task-plan").json()
        assert plan["goal"] == "Ship the fix" and plan["status"]["next_action"]["id"] == "fix"
        assert client.put(base + f"/sessions/{sessions[0]['id']}/task-plan", json={}).status_code in {405, 404}


def test_plan_is_scoped_to_the_run_session_and_policy(tmp_path):
    async def scenario():
        model = PlanModel()
        instance = await open_instance(tmp_path / "home", model=model)
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, tmp_path / "workspace", max_steps=8)
            await kernel_policy(instance, agent)
            turn = await app.submit_turn(agent, None, "plan", "Fix the failing check and verify", mode="agent")
            final = await settle_turn(app, agent, turn["run_id"])
            assert final["state"] == "succeeded", final
            sessions = await app.query("sessions", agent)
            other = [row for row in sessions if row["id"] != final["session_id"]]
            if other:
                empty = await app.session_task_plan(agent, other[0]["id"])
                assert empty["revision"] == 0 and empty["items"] == []
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())
