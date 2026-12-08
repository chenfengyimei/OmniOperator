"""DEV-01 engineering delivery evidence: red-to-green repair chains from real receipts.

The Run detail gains one optional ``delivery`` summary derived only from persisted action
receipts. These tests cover the pure derivation rules (wrong file, rewritten-after-check,
unknown effect, erased body, bounded history), a real worker round trip that fixes a
failing check, and the bounded follow-up that feeds unresolved checks back to the model.
"""

import asyncio
import hashlib
import sys

from omni_test_support.v2.execution import configure as configure
from omni_test_support.v2.execution import open_instance as open_instance
from omni_test_support.v2.execution import wait_state as wait_state

from omni.domain.contracts import Invocation, ModelReply
from omni.domain.engineering_delivery import MAX_ACTIONS, engineering_delivery, unresolved_followup
from omni.domain.routing import POLICY_DEFAULT
from omni.domain.verification_stop import MAX_VERIFY_NUDGES


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def write_action(identity, version, path="answer.txt", state="ok", effect="applied", pruned=None):
    return {
        "id": identity,
        "tool": "files_write",
        "state": state,
        "effect": effect,
        "arguments": {"path": path, "content": "x"},
        "result": {"data": {"workspace_path": path, "sha256": version, "replacements": 0}},
        "body_pruned_at": pruned,
        "created_at": "2026-12-07T00:00:00+00:00",
        "ended_at": "2026-12-07T00:00:01+00:00",
    }


def read_action(identity, version, path="answer.txt"):
    return {
        "id": identity,
        "tool": "files_read",
        "state": "ok",
        "effect": "none",
        "arguments": {"path": path},
        "result": {"data": {"workspace_path": path, "sha256": version}},
        "body_pruned_at": None,
        "created_at": "2026-12-07T00:00:02+00:00",
    }


def check_action(identity, exit_code, versions, argv=None):
    return {
        "id": identity,
        "tool": "shell_execute",
        "state": "ok" if exit_code == 0 else "error",
        "effect": "applied",
        "arguments": {"argv": argv or ["python", "-m", "pytest", "-q", "test_answer.py"], "cwd": "."},
        "result": {
            "data": {
                "exit_code": exit_code,
                "truncated": False,
                "verified_files": versions,
            }
        },
        "body_pruned_at": None,
        "created_at": "2026-12-07T00:00:03+00:00",
        "ended_at": "2026-12-07T00:00:04+00:00",
    }


def codes(delivery):
    return [item["code"] for item in delivery["pending"]]


def test_red_to_green_repair_is_accepted_only_with_matching_versions():
    first, fixed = digest("first"), digest("fixed")
    delivery = engineering_delivery(
        [
            write_action("write-1", first),
            check_action("check-1", 1, {"answer.txt": first}),
            write_action("write-2", fixed),
            check_action("check-2", 0, {"answer.txt": fixed}),
        ],
        goal="Fix the failing check",
    )
    assert delivery is not None
    assert delivery["state"] == "verified"
    assert delivery["target"] == {"text": "Fix the failing check", "source": "run_input"}
    assert delivery["pending"] == []
    assert delivery["files"][0]["path"] == "answer.txt"
    assert delivery["files"][0]["version"] == fixed
    assert delivery["files"][0]["verified_by"] == {
        "kind": "command_exit_and_file_version",
        "action_id": "check-2",
    }
    pair = delivery["checks"][0]
    assert pair["first_failure"] == "check-1" and pair["passing"] == "check-2"
    assert pair["accepted"] is True and pair["scope"] == "command_exit_and_file_version"
    assert [attempt["exit_code"] for attempt in pair["attempts"]] == [1, 0]
    assert delivery["counts"] == {
        "browser": 0,
        "browser_failed": 0,
        "files": 1,
        "verified_files": 1,
        "checks": 1,
        "failed_checks": 0,
        "accepted_checks": 1,
    }


def test_rewrite_after_passing_check_reports_missing_evidence():
    first, fixed = digest("first"), digest("fixed")
    delivery = engineering_delivery(
        [
            write_action("write-1", first),
            check_action("check-1", 1, {"answer.txt": first}),
            write_action("write-2", fixed),
            check_action("check-2", 0, {"answer.txt": fixed}),
            write_action("write-3", digest("after")),
        ]
    )
    assert delivery is not None
    assert delivery["state"] == "needs_review"
    assert "file_changed_after_check" in codes(delivery)
    assert delivery["files"][0]["verified_by"] is None
    assert delivery["checks"][0]["accepted"] is False


def test_check_that_tests_the_wrong_file_is_not_accepted():
    delivery = engineering_delivery(
        [
            write_action("write-1", digest("mine")),
            check_action("check-1", 1, {"answer.txt": digest("mine")}),
            write_action("write-2", digest("fixed")),
            check_action("check-2", 0, {"other.txt": digest("other")}),
        ]
    )
    assert delivery is not None
    assert delivery["state"] == "needs_review"
    assert "check_scope_miss" in codes(delivery)
    assert "file_unverified" in codes(delivery)
    assert delivery["files"][0]["verified_by"] is None


def test_failing_check_without_a_repass_stays_pending_and_feeds_followup():
    delivery = engineering_delivery(
        [
            write_action("write-1", digest("first")),
            check_action("check-1", 1, {"answer.txt": digest("first")}),
        ]
    )
    assert delivery is not None
    assert delivery["state"] == "needs_review"
    assert delivery["counts"]["failed_checks"] == 1
    followups = unresolved_followup(delivery)
    assert followups and "pytest" in followups[0] and "exited 1" in followups[0]


def test_readback_binds_the_final_version_without_a_command():
    delivery = engineering_delivery([write_action("write-1", digest("first")), read_action("read-1", digest("first"))])
    assert delivery is not None
    assert delivery["state"] == "verified"
    assert delivery["files"][0]["verified_by"] == {"kind": "file_readback", "action_id": "read-1"}


def test_unknown_effect_and_erased_body_are_reported_not_trusted():
    unknown = {
        "id": "act-unknown",
        "tool": "browser_click",
        "state": "unknown",
        "effect": "unknown",
        "arguments": {},
        "result": None,
        "body_pruned_at": None,
        "created_at": "2026-12-07T00:00:00+00:00",
    }
    delivery = engineering_delivery([write_action("write-1", digest("first")), unknown])
    assert delivery is not None and delivery["state"] == "needs_review"
    assert "unknown_effect" in codes(delivery)
    erased = engineering_delivery([write_action("write-1", digest("first"))], run_erased=True)
    assert erased is not None and "evidence_erased" in codes(erased)
    pruned_action = engineering_delivery(
        [write_action("write-1", digest("first")), write_action("write-2", digest("fixed"), pruned="2026-12-07")]
    )
    assert pruned_action is not None and pruned_action["evidence_erased"] is True


def test_bounded_history_and_unbound_command_are_explicit():
    delivery = engineering_delivery(
        [write_action("write-1", digest("first")), check_action("check-1", 0, {})],
    )
    assert delivery is not None and delivery["state"] == "needs_review"
    assert "check_unbound" in codes(delivery)
    limited = engineering_delivery(
        [check_action(f"check-{index}", 0, {}) for index in range(MAX_ACTIONS + 1)], limited=True
    )
    assert limited is not None and limited["history_limited"] is True
    assert "history_limited" in codes(limited)


def test_command_only_run_reports_command_scope():
    delivery = engineering_delivery([check_action("check-1", 0, {})])
    assert delivery is not None
    assert delivery["state"] == "verified"
    assert delivery["checks"][0]["scope"] == "command_exit"
    assert delivery["files"] == []


def test_plain_chat_run_has_no_delivery_summary():
    plain = {
        "id": "act-plain",
        "tool": "calendar_list",
        "state": "ok",
        "effect": "none",
        "arguments": {},
        "result": {"data": {}},
        "body_pruned_at": None,
        "created_at": "2026-12-07T00:00:00+00:00",
    }
    assert engineering_delivery([plain]) is None
    assert engineering_delivery([]) is None


def repo_receipt(identity, tool, data, state="ok", effect="none", error_code=""):
    return {
        "id": identity,
        "tool": tool,
        "state": state,
        "effect": effect,
        "arguments": {},
        "result": {"data": data, "error_code": error_code},
        "body_pruned_at": None,
        "created_at": "2026-12-07T00:00:00+00:00",
        "ended_at": "2026-12-07T00:00:01+00:00",
    }


def test_repository_patch_receipts_supply_baseline_patch_scope_and_versions():
    baseline = "a" * 40
    fixed = digest("fixed")
    delivery = engineering_delivery(
        [
            repo_receipt("repo-status", "repo_status", {"baseline": baseline, "worktree_kind": "main"}),
            repo_receipt(
                "repo-diff",
                "repo_diff",
                {"baseline": baseline, "base": "HEAD", "changed_files": ["src/a.py"], "truncated": False},
            ),
            repo_receipt(
                "repo-apply",
                "repo_apply_patch",
                {
                    "baseline": baseline,
                    "changed_files": ["src/a.py"],
                    "versions": {"src/a.py": fixed},
                    "patch_sha256": digest("patch"),
                },
                effect="applied",
            ),
            read_action("read-1", fixed, path="src/a.py"),
        ]
    )
    assert delivery is not None
    assert delivery["baseline"] == baseline
    assert [row["kind"] for row in delivery["patches"]] == ["diff", "apply"]
    assert delivery["patches"][1]["files"] == ["src/a.py"]
    assert delivery["files"][0]["path"] == "src/a.py"
    assert delivery["files"][0]["version"] == fixed
    assert delivery["files"][0]["verified_by"] == {"kind": "file_readback", "action_id": "read-1"}
    assert delivery["state"] == "verified"


def test_refused_patch_is_reported_as_missing_evidence():
    conflicts = [{"reason": "working_tree_dirty", "path": "answer.txt"}]
    delivery = engineering_delivery(
        [
            repo_receipt(
                "repo-apply",
                "repo_apply_patch",
                {"conflicts": conflicts, "changed_files": ["answer.txt"]},
                state="error",
                effect="none",
                error_code="patch_conflict",
            )
        ]
    )
    assert delivery is not None
    assert delivery["state"] == "needs_review"
    assert "patch_conflict" in codes(delivery)
    assert any("repo_status" in line for line in unresolved_followup(delivery))


async def kernel_policy(instance, agent, **kernel):
    return await instance.routing.save(agent, {**POLICY_DEFAULT, "kernel": {"background_learning": False, **kernel}}, 0)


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


class ScriptedModel:
    def __init__(self, commands):
        self.commands = list(commands)
        self.snapshots = []

    async def complete(self, messages, tools, settings):
        self.snapshots.append([dict(message) for message in messages])
        if not self.commands:
            return ModelReply("Repaired and verified.", cost_micro=0)
        name, arguments = self.commands.pop(0)
        assert name in {tool.name for tool in tools}
        return ModelReply("", (Invocation("call-" + str(len(self.commands)), name, arguments),), cost_micro=0)


def test_run_detail_shows_red_to_green_repair_from_real_worker_receipts(tmp_path):
    fixed = "fixed contents"
    check_argv = [sys.executable, "-I", "verify.py"]
    commands = [
        ("files_write", {"path": "answer.txt", "content": "first contents"}),
        (
            "shell_execute",
            {
                "argv": check_argv,
                "cwd": ".",
                "verify_paths": ["answer.txt"],
            },
        ),
        (
            "files_write",
            {
                "path": "answer.txt",
                "content": fixed,
                "expected_sha256": digest("first contents"),
            },
        ),
        (
            "shell_execute",
            {
                "argv": check_argv,
                "cwd": ".",
                "verify_paths": ["answer.txt"],
            },
        ),
    ]

    async def scenario():
        model = ScriptedModel(commands)
        instance = await open_instance(tmp_path / "home", model=model)
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            work = tmp_path / "workspace"
            await workspace(instance, agent, work, max_steps=len(commands) + 1)
            await kernel_policy(instance, agent)
            # The check script itself is a pre-existing fixture, not a run action, so only
            # answer.txt is part of this run's delivered files.
            (work / "verify.py").write_text(
                "import pathlib, sys\n"
                "sys.exit(0 if pathlib.Path('answer.txt').read_text(encoding='utf-8') == 'fixed contents' else 1)\n",
                encoding="utf-8",
            )
            turn = await app.submit_turn(agent, None, "fix", "Fix the failing check", mode="agent")
            final = await settle_turn(app, agent, turn["run_id"])
            assert final["state"] == "succeeded", final
            delivery = final["delivery"]
            expected = hashlib.sha256((work / "answer.txt").read_bytes()).hexdigest()
            assert expected == hashlib.sha256(fixed.encode()).hexdigest()
            assert delivery["state"] == "verified", delivery
            assert delivery["target"] == {"text": "Fix the failing check", "source": "run_input_message"}
            assert [row["path"] for row in delivery["files"]] == ["answer.txt"]
            assert delivery["files"][0]["version"] == expected
            assert delivery["files"][0]["verified_by"]["kind"] == "command_exit_and_file_version"
            pair = delivery["checks"][0]
            assert pair["accepted"] is True
            assert len(pair["attempts"]) == 2
            assert [attempt["passed"] for attempt in pair["attempts"]] == [False, True]
            assert pair["attempts"][0]["verified_files"]["answer.txt"] == digest("first contents")
            assert pair["attempts"][1]["verified_files"]["answer.txt"] == expected
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_run_detail_marks_file_rewritten_after_the_passing_check(tmp_path):
    commands = [
        ("files_write", {"path": "answer.txt", "content": "first contents"}),
        (
            "shell_execute",
            {
                "argv": [sys.executable, "-I", "-c", "raise SystemExit(0)"],
                "verify_paths": ["answer.txt"],
            },
        ),
        (
            "files_write",
            {
                "path": "answer.txt",
                "content": "changed after the check",
                "expected_sha256": digest("first contents"),
            },
        ),
    ]

    async def scenario():
        model = ScriptedModel(commands)
        instance = await open_instance(tmp_path / "home", model=model)
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            work = tmp_path / "workspace"
            await workspace(instance, agent, work, max_steps=len(commands) + 1)
            await kernel_policy(instance, agent)
            turn = await app.submit_turn(agent, None, "fix", "Verify then edit", mode="agent")
            final = await settle_turn(app, agent, turn["run_id"])
            assert final["state"] == "succeeded", final
            delivery = final["delivery"]
            assert delivery["state"] == "needs_review", delivery
            assert "file_changed_after_check" in codes(delivery)
            assert delivery["files"][0]["version"] == hashlib.sha256((work / "answer.txt").read_bytes()).hexdigest()
            assert delivery["files"][0]["verified_by"] is None
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_unresolved_check_feeds_the_bounded_follow_up_then_finishes(tmp_path):
    failing = (
        "shell_execute",
        {
            "argv": [sys.executable, "-I", "-c", "raise SystemExit(1)"],
            "verify_paths": ["probe.txt"],
        },
    )

    async def scenario():
        class AlwaysFailing:
            def __init__(self):
                self.snapshots = []

            async def complete(self, messages, tools, settings):
                self.snapshots.append([dict(message) for message in messages])
                assert failing[0] in {tool.name for tool in tools}
                if not any(message.get("role") == "tool" for message in messages):
                    return ModelReply("", (Invocation("fail", failing[0], failing[1]),), cost_micro=0)
                return ModelReply("Could not fix it.", cost_micro=0)

        model = AlwaysFailing()
        instance = await open_instance(tmp_path / "home", model=model, verify_on_stop=True)
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            work = tmp_path / "workspace"
            await workspace(instance, agent, work, max_steps=4)
            await kernel_policy(instance, agent)
            (work / "probe.txt").write_text("probe", encoding="utf-8")
            turn = await app.submit_turn(agent, None, "probe", "Run the failing check", mode="agent")
            final = await settle_turn(app, agent, turn["run_id"])
            assert final["state"] == "succeeded", final
            assert final["delivery"]["state"] == "needs_review"
            nudges = [
                message
                for message in model.snapshots[-1]
                if message.get("role") == "user" and str(message.get("content", "")).startswith("[System:")
            ]
            assert len(nudges) == MAX_VERIFY_NUDGES
            assert "exited 1" in str(nudges[-1]["content"])
            assert "SAME check command" in str(nudges[-1]["content"])
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())
