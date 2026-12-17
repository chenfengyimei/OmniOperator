"""Hook lifecycle, replay dedupe, guard boundaries and task-scoped extension references."""

import asyncio
import time

import pytest
from omni_test_support.v2.extensions import authorization, installation, plugin_source
from omni_test_support.v2.hooks import (
    ACTION_SETTLED,
    HOOK_READ,
    TOOL_BEFORE_DISPATCH,
    ScriptModel,
    ToolModel,
    create_hook,
    enable_hook,
    failing_guard_handler,
    failing_receipt_handler,
    open_hooks_instance,
    run_events,
    side_effect_receipt_handler,
    slow_receipt_handler,
    subscription,
    wait_run,
)
from omni_test_support.v2.skills import markdown

from omni.domain.contracts import BusinessError, Invocation


def test_hook_lifecycle_revision_dry_run_rollback_and_last_invocation(tmp_path):
    async def scenario():
        model = ToolModel((Invocation("probe-1", HOOK_READ.name, {"value": "alpha"}),))
        instance, agent, read, _write = await open_hooks_instance(tmp_path, model=model)
        try:
            created = await instance.hooks.hooks.create(
                agent, subscription("observe-dispatch", TOOL_BEFORE_DISPATCH, "observe.dispatch")
            )
            assert created["enabled"] is False and created["revision"] == 1 and len(created["sha256"]) == 64

            # A dry run is read-only: it selects the handler, returns a bounded summary
            # and never persists an invocation or produces an effect.
            dry = await instance.hooks.hooks.dry_run(
                agent, created["id"], {"tool": HOOK_READ.name, "writes": False, "arguments": {"value": "x"}}
            )
            assert dry["selected"] is True and dry["would_block"] is False and dry["effects_allowed"] is False
            assert dry["summary"]["tool"] == HOOK_READ.name
            scoped_hook = await instance.hooks.hooks.create(
                agent,
                subscription("scoped-observer", TOOL_BEFORE_DISPATCH, "observe.dispatch", task_key="dev-06"),
            )
            skipped = await instance.hooks.hooks.dry_run(
                agent, scoped_hook["id"], {"tool": HOOK_READ.name, "writes": False, "arguments": {}}
            )
            assert skipped["selected"] is False
            await instance.hooks.hooks.delete(agent, scoped_hook["id"], {"revision": scoped_hook["revision"]})
            assert (await instance.hooks.hooks.invocations(agent))["items"] == []

            enabled = await enable_hook(instance, agent, created["id"])
            assert enabled["enabled"] is True and enabled["revision"] == 2
            receipt = await instance.application.submit_turn(agent, None, "hooked", "probe once")
            run = await wait_run(instance, agent, receipt["run_id"])
            assert run["state"] == "succeeded", run
            assert [call[0] for call in read.calls] == [HOOK_READ.name]

            page = await instance.hooks.hooks.invocations(agent)
            assert len(page["items"]) == 1
            invocation = page["items"][0]
            assert invocation["event"] == TOOL_BEFORE_DISPATCH and invocation["tool"] == HOOK_READ.name
            assert invocation["state"] == "ok" and invocation["summary"]["writes"] is False
            detail = await instance.hooks.hooks.get(agent, created["id"])
            assert detail["last_invocation"]["state"] == "ok"

            updated = await instance.hooks.hooks.update(
                agent,
                created["id"],
                {
                    "revision": enabled["revision"],
                    **subscription(
                        "observe-dispatch",
                        TOOL_BEFORE_DISPATCH,
                        "observe.dispatch",
                        scope={"denied_tools": [HOOK_READ.name]},
                    ),
                },
            )
            assert updated["revision"] == 3 and updated["scope"]["denied_tools"] == [HOOK_READ.name]
            history = await instance.hooks.hooks.history(agent, created["id"])
            assert [row["revision"] for row in history["items"]] == [1, 2, 3]
            assert enabled["sha256"] != updated["sha256"]

            rolled = await instance.hooks.hooks.rollback(agent, created["id"], {"revision": 3, "target_revision": 1})
            assert rolled["enabled"] is False and rolled["revision"] == 4
            assert rolled["scope"] == {"tools": [], "denied_tools": [], "writes_only": False}
            await instance.hooks.hooks.delete(agent, created["id"], {"revision": 4})
            assert (await instance.hooks.hooks.page(agent))["items"] == []
            assert (await instance.hooks.hooks.invocations(agent))["items"] == []
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_replayed_receipt_is_deduplicated_and_side_effect_uses_approval_and_ledger(tmp_path):
    async def scenario():
        model = ToolModel((Invocation("probe-1", HOOK_READ.name, {"value": "beta"}),))
        instance, agent, read, write = await open_hooks_instance(
            tmp_path, model=model, handlers=(side_effect_receipt_handler(),)
        )
        try:
            await create_hook(instance, agent, subscription("apply-on-receipt", ACTION_SETTLED, "observe.apply"))
            receipt = await instance.application.submit_turn(agent, None, "effect", "probe once")

            approval = None
            async with asyncio.timeout(60):
                while approval is None:
                    pending = await instance.application.approvals(agent)
                    approval = pending[0] if pending else None
                    if approval is None:
                        await asyncio.sleep(0.01)
            # The handler's own action keeps the ordinary owner approval path.
            assert approval["tool"] == "hook_apply"
            await instance.application.approve(agent, approval["id"], True, approval["policy_revision"])

            run = await wait_run(instance, agent, receipt["run_id"])
            assert run["state"] == "succeeded", run
            assert [call[0] for call in read.calls] == [HOOK_READ.name]
            assert [call[0] for call in write.calls] == ["hook_apply"]
            actions = await instance.application.query("actions", agent, run_id=receipt["run_id"])
            assert sorted(row["tool"] for row in actions) == ["hook_apply", HOOK_READ.name]
            deadline = time.monotonic() + 60
            while True:
                invocations = await instance.hooks.hooks.invocations(agent, run_id=receipt["run_id"])
                assert len(invocations["items"]) == 1
                summary = invocations["items"][0]["summary"]
                if summary is not None:
                    break
                assert time.monotonic() < deadline, invocations
                await asyncio.sleep(0.1)
            assert summary["effect_tool"] == "hook_apply" and summary["status"] == "ok"

            # Replaying the same settlement event invokes nothing again and repeats no effect.
            probe_action = next(row for row in actions if row["tool"] == HOOK_READ.name)
            replay = await instance.hooks.hooks.after_receipt(
                agent,
                receipt["run_id"],
                action_id=probe_action["id"],
                tool=HOOK_READ.name,
                state="ok",
                effect="none",
                error_code="",
                policy=probe_action["policy_revision"],
            )
            assert replay["invoked"] == 1
            assert len((await instance.hooks.hooks.invocations(agent, run_id=receipt["run_id"]))["items"]) == 1
            assert len(write.calls) == 1
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_guard_blocks_dispatch_and_guard_failure_keeps_action_undispatched(tmp_path):
    async def scenario():
        model = ToolModel((Invocation("probe-1", HOOK_READ.name, {"value": "gamma"}),))
        instance, agent, read, write = await open_hooks_instance(
            tmp_path, model=model, handlers=(failing_guard_handler(),)
        )
        try:
            blocked_hook = await create_hook(
                instance,
                agent,
                subscription(
                    "deny-probe",
                    TOOL_BEFORE_DISPATCH,
                    "guard.conditions",
                    scope={"denied_tools": [HOOK_READ.name]},
                ),
            )
            receipt = await instance.application.submit_turn(agent, None, "blocked", "probe")
            run = await wait_run(instance, agent, receipt["run_id"])
            assert run["state"] == "succeeded", run
            assert read.calls == [] and write.calls == []
            assert await instance.application.query("actions", agent, run_id=receipt["run_id"]) == []
            invocations = (await instance.hooks.hooks.invocations(agent, run_id=receipt["run_id"]))["items"]
            assert len(invocations) == 1 and invocations[0]["state"] == "blocked"
            events = await run_events(instance, agent, receipt["run_id"])
            assert any(row["kind"] == "hook.blocked" for row in events)
            await instance.hooks.hooks.delete(agent, blocked_hook["id"], {"revision": blocked_hook["revision"]})

            # A guard that cannot decide keeps the attempted tool undispatched and the
            # failure is retrievable from the Run's own events and hook receipts.
            await create_hook(
                instance,
                agent,
                subscription("unavailable-guard", TOOL_BEFORE_DISPATCH, "guard.failing"),
            )
            second = await instance.application.submit_turn(agent, None, "guard-failed", "probe")
            second_run = await wait_run(instance, agent, second["run_id"])
            assert second_run["state"] == "succeeded", second_run
            assert read.calls == [] and write.calls == []
            assert await instance.application.query("actions", agent, run_id=second["run_id"]) == []
            failed = (await instance.hooks.hooks.invocations(agent, run_id=second["run_id"]))["items"]
            assert len(failed) == 1
            assert failed[0]["state"] == "guard_failed" and failed[0]["error_code"] == "hook_handler_failed"
            assert failed[0]["summary"]["tool"] == HOOK_READ.name
            assert len(failed[0]["summary"]["arguments_sha256"]) == 64
            second_events = await run_events(instance, agent, second["run_id"])
            assert any(row["kind"] == "hook.guard_failed" for row in second_events)
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_observation_failure_is_recorded_but_run_and_action_continue(tmp_path):
    async def scenario():
        model = ToolModel((Invocation("probe-1", HOOK_READ.name, {"value": "delta"}),))
        instance, agent, read, _write = await open_hooks_instance(
            tmp_path, model=model, handlers=(failing_receipt_handler(),)
        )
        try:
            await create_hook(instance, agent, subscription("failing-observer", ACTION_SETTLED, "observe.failing"))
            receipt = await instance.application.submit_turn(agent, None, "observe", "probe once")
            run = await wait_run(instance, agent, receipt["run_id"])
            assert run["state"] == "succeeded", run
            assert [call[0] for call in read.calls] == [HOOK_READ.name]
            actions = await instance.application.query("actions", agent, run_id=receipt["run_id"])
            assert len(actions) == 1 and actions[0]["state"] == "ok"
            invocations = (await instance.hooks.hooks.invocations(agent, run_id=receipt["run_id"]))["items"]
            assert len(invocations) == 1
            assert invocations[0]["state"] == "failed" and invocations[0]["error_code"] == "hook_handler_failed"
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_bounded_handler_time_is_recorded_and_run_continues(tmp_path):
    async def scenario():
        model = ToolModel((Invocation("probe-1", HOOK_READ.name, {"value": "slow"}),))
        instance, agent, read, _write = await open_hooks_instance(
            tmp_path, model=model, handlers=(slow_receipt_handler(),)
        )
        try:
            await create_hook(instance, agent, subscription("slow-observer", ACTION_SETTLED, "observe.slow"))
            receipt = await instance.application.submit_turn(agent, None, "slow", "probe once")
            run = await wait_run(instance, agent, receipt["run_id"])
            assert run["state"] == "succeeded", run
            assert [call[0] for call in read.calls] == [HOOK_READ.name]
            invocations = (await instance.hooks.hooks.invocations(agent, run_id=receipt["run_id"]))["items"]
            assert len(invocations) == 1
            assert invocations[0]["state"] == "failed" and invocations[0]["error_code"] == "hook_timeout"
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_task_uses_reviewed_skill_authorized_plugin_and_hook_then_revocation_blocks_dispatch(tmp_path):
    async def scenario():
        called = tmp_path / "plugin-called"
        model = ScriptModel(
            (
                (Invocation("pause-1", "hook_apply", {"value": "first"}),),
                (Invocation("plugin-1", "ext__fixture__echo", {"value": "plugin-value"}),),
            )
        )
        instance, agent, _read, _write = await open_hooks_instance(tmp_path, model=model)
        try:
            source = plugin_source(tmp_path / "source", call_marker=called)
            extension = await instance.extensions.install(agent, installation(source))
            await instance.extensions.authorize(agent, extension["id"], authorization(extension))
            skill = await instance.skills.save(agent, markdown())
            await instance.skills.state(
                agent,
                skill["id"],
                skill["revision"],
                "enabled",
                skill["revision_id"],
                skill["manifest_sha256"],
            )
            # One development task references a reviewed skill revision, one authorized
            # plugin snapshot and one enabled hook subscription.
            await instance.hooks.tasks.bind(
                agent,
                "dev-06",
                {"kind": "skill", "skill_id": skill["id"], "revision_id": skill["revision_id"]},
            )
            await instance.hooks.tasks.bind(
                agent,
                "dev-06",
                {"kind": "extension", "extension_id": extension["id"], "tool": "ext__fixture__echo"},
            )
            await create_hook(
                instance,
                agent,
                subscription("task-observer", TOOL_BEFORE_DISPATCH, "observe.dispatch", task_key="dev-06"),
            )
            detail = await instance.hooks.tasks.detail(agent, "dev-06")
            assert detail["state"] == "valid" and len(detail["items"]) == 2
            preview = await instance.application.runtime_tools(agent, task_key="dev-06")
            assert preview["task"]["state"] == "valid"
            assert "ext__fixture__echo" in {item["name"] for item in preview["items"]}

            receipt = await instance.application.submit_turn(
                agent,
                None,
                "task-run",
                "deliver the engineering task",
                skill_ids=(skill["id"],),
                task_key="dev-06",
            )
            approval = None
            async with asyncio.timeout(15):
                while approval is None:
                    pending = await instance.application.approvals(agent)
                    approval = pending[0] if pending else None
                    if approval is None:
                        await asyncio.sleep(0.01)
            assert approval["tool"] == "hook_apply"
            current = await instance.extensions.get(agent, extension["id"])
            disabled = await instance.extensions.disable(agent, extension["id"], current["revision"])
            assert disabled["enabled"] is False
            await instance.application.approve(agent, approval["id"], True, approval["policy_revision"])
            run = await wait_run(instance, agent, receipt["run_id"])
            assert run["state"] == "succeeded", run

            # The captured tool surface included the plugin, but the real dispatch point
            # re-checked the live grant: nothing ran and the Run records the denial.
            assert not called.exists()
            actions = await instance.application.query("actions", agent, run_id=receipt["run_id"])
            assert sorted(row["tool"] for row in actions) == ["hook_apply"]
            events = await run_events(instance, agent, receipt["run_id"])
            denied = [row for row in events if row["kind"] == "task.binding_denied"]
            assert len(denied) == 1 and denied[0]["data"]["tool"] == "ext__fixture__echo"
            hooks = (await instance.hooks.hooks.invocations(agent, run_id=receipt["run_id"]))["items"]
            assert any(row["state"] == "ok" and row["tool"] == "hook_apply" for row in hooks)

            after = await instance.hooks.tasks.detail(agent, "dev-06")
            assert after["state"] == "attention"
            assert after["blocked_tools"] == ["ext__fixture__echo"]
            assert any(item["kind"] == "extension" and item["state"] == "revoked" for item in after["items"])
            extension_item = next(item for item in after["items"] if item["kind"] == "extension")
            assert any(step for step in extension_item["next_steps"])
            stale_preview = await instance.application.runtime_tools(agent, task_key="dev-06")
            assert "ext__fixture__echo" not in {item["name"] for item in stale_preview["items"]}
            guard = await instance.hooks.tasks.guard_dispatch(agent, receipt["run_id"], "ext__fixture__echo")
            assert guard["code"] == "task_extension_revoked" and guard["state"] == "revoked"

            # Unbinding removes the reference (and its run-time meaning); deleting the
            # last reviewed reference leaves no task to scope a Run to.
            await instance.hooks.tasks.unbind(agent, "dev-06", "skill")
            remaining = await instance.hooks.tasks.detail(agent, "dev-06")
            assert [item["kind"] for item in remaining["items"]] == ["extension"]
            empty = await instance.hooks.tasks.unbind(agent, "dev-06", "extension")
            assert empty["state"] == "empty" and empty["items"] == []
            with pytest.raises(BusinessError) as gone:
                await instance.hooks.tasks.detail(agent, "dev-06")
            assert gone.value.code == "task_not_found"
        finally:
            assert (await instance.close())["complete"]

    asyncio.run(scenario())


def test_mcp_task_binding_is_rechecked_at_preview_and_dispatch_after_revoke(tmp_path):
    from omni_test_support.v2.mcp_flow import authorize_search, configure, connect, owner_client
    from omni_test_support.v2.mcp_flow import wait_run as http_wait_run
    from omni_test_support.v2.v2_mcp_helpers import stdio_server

    definition, _ = stdio_server(tmp_path / "server", "ok", tmp_path / "calls.log")
    model = ScriptModel(
        (
            (Invocation("pause-1", "files_write", {"path": "probe.txt", "content": "paused"}),),
            (Invocation("mcp-1", "mcp__notes__search", {"q": "x"}),),
        )
    )
    client, _agent, base = owner_client(tmp_path, model)
    try:
        config = configure(client, base, "notes", definition)
        assert connect(client, base, config)["connected"] is True
        catalog = client.get(base + f"/mcp/servers/{config['id']}/catalog").json()
        search = next(row for row in catalog["items"] if row["name"] == "search")
        authorize_search(client, base, config, search)
        fingerprint = catalog["catalog"]["fingerprint"]

        bound = client.put(
            base + "/extensions/tasks/mcp-dev",
            json={"kind": "mcp", "config_id": config["id"], "tool": "mcp__notes__search"},
        )
        assert bound.status_code == 200, bound.text
        assert bound.json()["state"] == "valid"
        created = client.post(
            base + "/extensions/hooks",
            json={
                "name": "mcp-observer",
                "event": "tool.before_dispatch",
                "task_key": "mcp-dev",
                "handler_id": "observe.dispatch",
                "scope": {},
            },
        )
        assert created.status_code == 201, created.text
        assert created.json()["enabled"] is False
        enabled = client.post(
            base + f"/extensions/hooks/{created.json()['id']}/state",
            json={"revision": created.json()["revision"], "enabled": True},
        )
        assert enabled.status_code == 200, enabled.text
        preview = client.get(base + "/runtime-tools", params={"task_key": "mcp-dev", "lookup": "mcp__notes__search"})
        assert preview.status_code == 200, preview.text
        assert preview.json()["task"]["state"] == "valid"
        assert [item["name"] for item in preview.json()["items"]] == ["mcp__notes__search"]

        receipt = client.post(
            base + "/turns",
            json={"key": "mcp-task", "message": "deliver", "mode": "agent", "task_key": "mcp-dev"},
        ).json()
        approval = None
        deadline = time.monotonic() + 60
        while approval is None and time.monotonic() < deadline:
            items = client.get(base + "/approvals").json()["items"]
            approval = items[0] if items else None
            if approval is None:
                time.sleep(0.01)
        assert approval is not None and approval["tool"] == "files_write"

        # The MCP grant is revoked while the accepted Run still waits for approval;
        # the real dispatch point must re-check and refuse the captured tool.
        revoked = client.put(
            base + f"/mcp/servers/{config['id']}/tools/{search['tool_id']}/authorization",
            json={
                "catalog_fingerprint": fingerprint,
                "read_only": True,
                "authorized": False,
                "evidence": "owner revoked before dispatch",
            },
        )
        assert revoked.status_code == 200, revoked.text
        denied = client.post(
            base + f"/approvals/{approval['id']}",
            json={"allowed": False, "policy_revision": approval["policy_revision"]},
        )
        assert denied.status_code == 200, denied.text
        run = http_wait_run(client, base, receipt["run_id"])
        assert run["state"] == "succeeded", run
        assert not (tmp_path / "calls.log").exists() or (tmp_path / "calls.log").read_text(encoding="utf-8") == ""
        events = client.get(base + f"/runs/{receipt['run_id']}/events").json()
        kinds = {row["kind"] for row in events["items"]}
        assert "task.binding_denied" in kinds
        calls = client.get(base + f"/mcp/servers/{config['id']}/calls").json()
        assert calls["items"] == []

        after = client.get(base + "/runtime-tools", params={"task_key": "mcp-dev"}).json()
        assert after["task"]["state"] == "attention"
        assert after["task"]["blocked_tools"] == ["mcp__notes__search"]
        assert "mcp__notes__search" not in {item["name"] for item in after["items"]}
        # The existing extension management entry exposes hook lifecycle and the last
        # invocation result alongside the plugin records.
        managed = client.get(base + "/extensions").json()
        hook_item = next(row for row in managed["hooks"]["items"] if row["name"] == "mcp-observer")
        assert hook_item["enabled"] is True and hook_item["last_invocation"]["state"] == "ok"
        assert any(row["id"] == "observe.dispatch" for row in managed["hooks"]["handlers"])
        task_hooks = client.get(base + "/extensions/hooks/handlers").json()
        assert any(row["id"] == "guard.conditions" for row in task_hooks["items"])
    finally:
        client.__exit__(None, None, None)
