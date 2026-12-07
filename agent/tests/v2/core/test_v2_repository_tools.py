"""DEV-02 local repository tools: fixed git reads, isolated worktrees, baseline-guarded patches.

The domain tests cover the pure planning/parsing rules; the end-to-end tests drive a real
worker and a real temporary git repository through the normal agent loop, so receipts and
approvals are exercised exactly as in production.
"""

import asyncio
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

from omni_test_support.v2.execution import ActionResult as ActionResult
from omni_test_support.v2.execution import Capability as Capability
from omni_test_support.v2.execution import Effect as Effect
from omni_test_support.v2.execution import Invocation as Invocation
from omni_test_support.v2.execution import ModelReply as ModelReply
from omni_test_support.v2.execution import Outcome as Outcome
from omni_test_support.v2.execution import ToolSpec as ToolSpec
from omni_test_support.v2.execution import configure as configure
from omni_test_support.v2.execution import open_instance as open_instance
from sqlalchemy import select

from omni.adapters.persistence import schema as s
from omni.domain import repository_tools
from omni.domain.routing import POLICY_DEFAULT


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def test_revision_pathspec_and_branch_are_bounded():
    assert repository_tools.valid_revision("HEAD") == "HEAD"
    assert repository_tools.valid_revision("HEAD~3") == "HEAD~3"
    assert repository_tools.valid_revision("a" * 40) == "a" * 40
    for bad in ("--upload-pack=x", "master", "HEAD;rm -rf /", "", None, "HEAD~0"):
        assert repository_tools.valid_revision(bad) == "", bad
    assert repository_tools.valid_pathspec("src/omni/engine.py") == "src/omni/engine.py"
    assert repository_tools.valid_pathspec("src\\omni\\engine.py") == "src/omni/engine.py"
    for bad in ("../outside", "/etc/passwd", "C:/x", ":(glob)**", "-p", "", "a/../b"):
        assert repository_tools.valid_pathspec(bad) == "", bad
    assert repository_tools.valid_branch("omni/dev-2.1") == "omni/dev-2.1"
    assert repository_tools.valid_branch("-bad") == ""
    assert repository_tools.valid_relative_target(".worktrees/iso") == ".worktrees/iso"


def test_fixed_git_configuration_ignores_inherited_control_variables():
    env = repository_tools.git_env({"PATH": "x", "GIT_DIR": "/elsewhere", "git_work_tree": "y", "HOME": "h"})
    assert "GIT_DIR" not in env and "git_work_tree" not in env
    assert env["GIT_TERMINAL_PROMPT"] == "0" and env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert env["GIT_OPTIONAL_LOCKS"] == "0" and env["PATH"] == "x"
    argv = repository_tools.git_argv("status", "--porcelain=v2")
    assert argv[:3] == ["git", "--no-pager", "--no-optional-locks"]
    assert argv[-2:] == ["status", "--porcelain=v2"]


def test_status_porcelain_is_parsed_into_a_bounded_baseline():
    text = "\x00".join(
        [
            "# branch.oid " + "a" * 40,
            "# branch.head main",
            "# branch.ab +2 -1",
            "1 .M N... 100644 100644 100644 " + "b" * 40 + " " + "b" * 40 + " src/omni/engine.py",
            "? notes/new file.md",
            "? .worktrees/iso/",
            "",
        ]
    )
    facts = repository_tools.parse_status_porcelain(text)
    assert facts["baseline"] == "a" * 40
    assert facts["branch"] == "main" and facts["detached"] is False
    assert (facts["ahead"], facts["behind"]) == (2, 1)
    assert [row["path"] for row in facts["changes"]] == ["src/omni/engine.py", "notes/new file.md", ".worktrees/iso"]
    detached = repository_tools.parse_status_porcelain(
        "\x00".join(["# branch.oid " + "c" * 40, "# branch.head (detached)", ""])
    )
    assert detached["detached"] is True and detached["branch"] == ""


def test_patch_targets_and_conflicts_are_derived_from_the_patch():
    patch = (
        "diff --git a/src/a.py b/src/a.py\n"
        "--- a/src/a.py\n"
        "+++ b/src/a.py\n"
        "@@ -1 +1 @@\n"
        "-old\n"
        "+new\n"
        "diff --git a/docs/b.md b/docs/b.md\n"
        "--- a/docs/b.md\n"
        "+++ b/docs/b.md\n"
        "@@ -1 +1 @@\n"
        "-x\n"
        "+y\n"
    )
    assert repository_tools.parse_patch_files(patch) == ["src/a.py", "docs/b.md"]
    assert repository_tools.parse_patch_files("not a patch") == []
    baseline = "a" * 40
    assert (
        repository_tools.patch_conflicts(
            expected_baseline=baseline, current_baseline=baseline, dirty_paths=[], patch_paths=["src/a.py"]
        )
        == []
    )
    changed = repository_tools.patch_conflicts(
        expected_baseline=baseline, current_baseline="b" * 40, dirty_paths=["src/a.py"], patch_paths=["src/a.py"]
    )
    assert [row["reason"] for row in changed] == ["baseline_changed", "working_tree_dirty"]
    assert repository_tools.bounded_patch("diff --git a/x b/x") is not None
    assert repository_tools.bounded_patch("x" * (repository_tools.MAX_PATCH_CHARS + 1)) is None
    assert repository_tools.bounded_patch(42) is None


def test_command_receipts_distinguish_results_launch_timeout_and_unknown():
    classify = repository_tools.command_receipt
    assert classify(state="ok", effect="applied", exit_code=0) == repository_tools.RECEIPT_PASSED
    assert classify(state="error", effect="applied", exit_code=1) == repository_tools.RECEIPT_TEST_FAILED
    assert classify(state="error", effect="none", error_code="command_unavailable") == (
        repository_tools.RECEIPT_COMMAND_UNAVAILABLE
    )
    assert classify(state="unknown", effect="unknown", error_code="command_timeout") == (
        repository_tools.RECEIPT_COMMAND_TIMEOUT
    )
    assert classify(state="unknown", effect="unknown") == repository_tools.RECEIPT_OUTCOME_UNKNOWN
    assert classify(state="error", effect="none", error_code="command_failed") == (
        repository_tools.RECEIPT_COMMAND_FAILED
    )


def _git(cwd, *args, check=True):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=check,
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


def init_repository(path: Path) -> str:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    (path / "answer.txt").write_text("first contents", encoding="utf-8")
    (path / "docs").mkdir()
    (path / "docs" / "notes.md").write_text("notes", encoding="utf-8")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "base")
    return _git(path, "rev-parse", "HEAD").stdout.strip()


async def kernel_policy(instance, agent):
    await instance.routing.save(agent, {**POLICY_DEFAULT, "kernel": {"background_learning": False}}, 0)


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


async def action_rows(instance, agent, run_id):
    def read(unit):
        return [
            dict(row)
            for row in unit.connection.execute(
                select(s.actions.c.tool, s.actions.c.state, s.actions.c.effect, s.actions.c.result)
                .where(s.actions.c.agent_id == agent, s.actions.c.run_id == run_id)
                .order_by(s.actions.c.created_at)
            ).mappings()
        ]

    return await instance._database.read(read)


def tool_data(row):
    result = row["result"] if isinstance(row["result"], dict) else {}
    data = result.get("data") if isinstance(result.get("data"), dict) else {}
    return data


PATCH_BODY = (
    "diff --git a/answer.txt b/answer.txt\n"
    "--- a/answer.txt\n"
    "+++ b/answer.txt\n"
    "@@ -1 +1 @@\n"
    "-first contents\n"
    "+patched contents\n"
)


class RepoCycleModel:
    """Drive repo_status → write → diff → revert → apply patch → isolated worktree."""

    def __init__(self):
        self.stage = 0
        self.baseline = ""
        self.patch = ""

    def last_tool(self, messages):
        return str(next((row["content"] for row in reversed(messages) if row.get("role") == "tool"), ""))

    async def complete(self, messages, tools, settings):
        offered = {tool.name for tool in tools}
        if self.stage == 0:
            assert "repo_status" in offered and "repo_diff" in offered and "repo_apply_patch" in offered
            self.stage = 1
            return ModelReply("", (Invocation("s0", "repo_status", {}),), cost_micro=0)
        if self.stage == 1:
            match = re.search(r"仓库基线 ([0-9a-f]{7,64})", self.last_tool(messages))
            assert match, self.last_tool(messages)
            self.baseline = match.group(1)
            self.stage = 2
            return ModelReply(
                "",
                (
                    Invocation(
                        "s1",
                        "files_write",
                        {
                            "path": "answer.txt",
                            "content": "fixed contents",
                            "expected_sha256": digest("first contents"),
                        },
                    ),
                ),
                cost_micro=0,
            )
        if self.stage == 2:
            self.stage = 3
            return ModelReply(
                "",
                (
                    Invocation(
                        "s2",
                        "repo_diff",
                        {"base": self.baseline, "paths": ["answer.txt"]},
                    ),
                ),
                cost_micro=0,
            )
        if self.stage == 3:
            text = self.last_tool(messages)
            assert "+fixed contents" in text, text
            self.patch = text.split("\n", 1)[1]
            self.stage = 4
            return ModelReply(
                "",
                (Invocation("s3", "shell_execute", {"argv": ["git", "checkout", "--", "answer.txt"], "cwd": "."}),),
                cost_micro=0,
            )
        if self.stage == 4:
            self.stage = 5
            return ModelReply(
                "",
                (
                    Invocation(
                        "s4",
                        "repo_apply_patch",
                        {"patch": self.patch, "expected_baseline": self.baseline},
                    ),
                ),
                cost_micro=0,
            )
        if self.stage == 5:
            self.stage = 6
            return ModelReply(
                "",
                (
                    Invocation(
                        "s5",
                        "repo_worktree",
                        {"base": self.baseline, "path": ".worktrees/isolated"},
                    ),
                ),
                cost_micro=0,
            )
        return ModelReply("Repository cycle done.", cost_micro=0)


def test_repo_status_diff_patch_and_isolated_worktree_round_trip(tmp_path):
    async def scenario():
        work = tmp_path / "workspace"
        baseline = init_repository(work)
        model = RepoCycleModel()
        instance = await open_instance(tmp_path / "home", model=model)
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, work, max_steps=10)
            await kernel_policy(instance, agent)
            turn = await app.submit_turn(agent, None, "repo", "Fix the tracked answer file", mode="agent")
            final = await settle_turn(app, agent, turn["run_id"])
            assert final["state"] == "succeeded", final
            assert (work / "answer.txt").read_text(encoding="utf-8") == "fixed contents"
            isolated = work / ".worktrees" / "isolated"
            assert isolated.is_dir()
            assert _git(isolated, "rev-parse", "HEAD").stdout.strip() == baseline
            assert (isolated / "answer.txt").read_text(encoding="utf-8") == "first contents"
            rows = await action_rows(instance, agent, turn["run_id"])
            by_tool = {row["tool"]: row for row in rows}
            status = tool_data(by_tool["repo_status"])
            assert status["baseline"] == baseline and status["worktree_kind"] == "main"
            diff = tool_data(by_tool["repo_diff"])
            assert diff["baseline"] == baseline
            assert diff["changed_files"] == ["answer.txt"]
            applied = tool_data(by_tool["repo_apply_patch"])
            assert by_tool["repo_apply_patch"]["state"] == "ok"
            assert by_tool["repo_apply_patch"]["effect"] == "applied"
            assert applied["baseline"] == baseline
            assert applied["versions"]["answer.txt"] == digest("fixed contents")
            worktree = tool_data(by_tool["repo_worktree"])
            assert worktree["worktree"] == ".worktrees/isolated"
            assert worktree["baseline"] == baseline
            # DEV-02.3: the same Run detail delivery summary carries the repository baseline
            # and both the read-only diff and the applied patch.
            delivery = final["delivery"]
            assert delivery["baseline"] == baseline
            assert [row["kind"] for row in delivery["patches"]] == ["diff", "apply"]
            assert delivery["files"][0]["path"] == "answer.txt"
            assert delivery["files"][0]["version"] == digest("fixed contents")
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


class ConflictModel:
    """Write an intersecting change, then try to apply patches that must not overwrite it."""

    def __init__(self):
        self.stage = 0
        self.baseline = ""

    async def complete(self, messages, tools, settings):
        last = str(next((row["content"] for row in reversed(messages) if row.get("role") == "tool"), ""))
        if self.stage == 0:
            self.stage = 1
            return ModelReply("", (Invocation("c0", "repo_status", {}),), cost_micro=0)
        if self.stage == 1:
            match = re.search(r"仓库基线 ([0-9a-f]{7,64})", last)
            assert match, last
            self.baseline = match.group(1)
            self.stage = 2
            return ModelReply(
                "",
                (
                    Invocation(
                        "c1",
                        "files_write",
                        {"path": "answer.txt", "content": "other edit", "expected_sha256": digest("first contents")},
                    ),
                ),
                cost_micro=0,
            )
        if self.stage == 2:
            self.stage = 3
            return ModelReply(
                "",
                (
                    Invocation(
                        "c2",
                        "repo_apply_patch",
                        {"patch": PATCH_BODY, "expected_baseline": self.baseline},
                    ),
                ),
                cost_micro=0,
            )
        if self.stage == 3:
            self.stage = 4
            return ModelReply(
                "",
                (
                    Invocation(
                        "c3",
                        "repo_apply_patch",
                        {"patch": PATCH_BODY, "expected_baseline": "0" * 40},
                    ),
                ),
                cost_micro=0,
            )
        return ModelReply("Conflicts preserved.", cost_micro=0)


def test_patch_application_preserves_intersecting_changes_and_reports_conflicts(tmp_path):
    async def scenario():
        work = tmp_path / "workspace"
        init_repository(work)
        instance = await open_instance(tmp_path / "home", model=ConflictModel())
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, work, max_steps=8)
            await kernel_policy(instance, agent)
            turn = await app.submit_turn(agent, None, "conflict", "Apply the prepared patch", mode="agent")
            final = await settle_turn(app, agent, turn["run_id"])
            assert final["state"] == "succeeded", final
            assert (work / "answer.txt").read_text(encoding="utf-8") == "other edit"
            rows = await action_rows(instance, agent, turn["run_id"])
            patches = [row for row in rows if row["tool"] == "repo_apply_patch"]
            assert len(patches) == 2
            for row in patches:
                assert row["state"] == "error" and row["effect"] == "none"
                assert row["result"]["error_code"] == "patch_conflict"
            dirty = tool_data(patches[0])["conflicts"]
            assert {"reason": "working_tree_dirty", "path": "answer.txt"} in dirty
            changed = tool_data(patches[1])["conflicts"]
            assert changed[0]["reason"] == "baseline_changed"
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


class ShellReceiptModel:
    def __init__(self):
        self.stage = 0

    async def complete(self, messages, tools, settings):
        if self.stage == 0:
            self.stage = 1
            return ModelReply(
                "", (Invocation("r0", "shell_execute", {"argv": ["omni-missing-executable-xyz"]}),), cost_micro=0
            )
        if self.stage == 1:
            self.stage = 2
            return ModelReply(
                "",
                (
                    Invocation(
                        "r1",
                        "shell_execute",
                        {
                            "argv": [sys.executable, "-I", "-c", "raise SystemExit(3)"],
                            "verify_paths": ["answer.txt"],
                        },
                    ),
                ),
                cost_micro=0,
            )
        return ModelReply("Receipts recorded.", cost_micro=0)


def test_shell_receipts_separate_launch_failure_from_test_failure(tmp_path):
    async def scenario():
        work = tmp_path / "workspace"
        init_repository(work)
        instance = await open_instance(tmp_path / "home", model=ShellReceiptModel())
        try:
            app = instance.application
            agent = await configure(app, instance._database)
            await workspace(instance, agent, work, max_steps=6)
            await kernel_policy(instance, agent)
            turn = await app.submit_turn(agent, None, "receipts", "Run the checks", mode="agent")
            final = await settle_turn(app, agent, turn["run_id"])
            assert final["state"] == "succeeded", final
            rows = [row for row in await action_rows(instance, agent, turn["run_id"]) if row["tool"] == "shell_execute"]
            assert len(rows) == 2
            missing, failed = rows
            assert missing["state"] == "error" and missing["effect"] == "none"
            assert missing["result"]["error_code"] == "command_unavailable"
            assert tool_data(missing)["argv_sha256"]
            assert failed["state"] == "error" and failed["effect"] == "applied"
            data = tool_data(failed)
            assert data["exit_code"] == 3
            assert data["cwd"] == "." and data["check_targets"] == ["answer.txt"]
            assert data["verified_files"]["answer.txt"] == digest("first contents")
            assert (
                repository_tools.command_receipt(
                    state=failed["state"], effect=failed["effect"], exit_code=data["exit_code"]
                )
                == repository_tools.RECEIPT_TEST_FAILED
            )
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


class SlowAdapter:
    async def invoke(self, name, arguments, *, operation_id, context):
        await asyncio.sleep(5)
        return ActionResult(Outcome.OK, "late", Effect.APPLIED)

    async def close(self, timeout_s):
        return True


class TimeoutModel:
    def __init__(self):
        self.called = False

    async def complete(self, messages, tools, settings):
        if not self.called:
            self.called = True
            return ModelReply("", (Invocation("t0", "slow_probe", {}),), cost_micro=0)
        return ModelReply("stopped", cost_micro=0)


def test_dispatched_timeout_is_recorded_as_a_known_reason_with_unknown_effect(tmp_path):
    async def scenario():
        spec = ToolSpec("slow_probe", "slow write probe", {"type": "object"}, writes=True, timeout_s=0.2)
        instance = await open_instance(
            tmp_path / "home",
            model=TimeoutModel(),
            capabilities=(Capability(spec, SlowAdapter()),),
        )
        try:
            app = instance.application
            instance.maintenance.stop_accepting()
            agent = await configure(app, instance._database)
            receipt = await app.submit_turn(agent, None, "timeout", "run the slow probe", mode="agent")
            run_id = receipt["run_id"]
            await settle_turn(app, agent, run_id)
            final = await app.get_run(agent, run_id)
            assert final["state"] == "failed", final
            assert final["error_code"] == "action_outcome_unknown"
            rows = await action_rows(instance, agent, run_id)
            probe = next(row for row in rows if row["tool"] == "slow_probe")
            assert probe["state"] == "unknown" and probe["effect"] == "unknown"
            assert probe["result"]["error_code"] == "capability_timeout"
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())
