"""Schedule forms, readback and occurrence decisions through the normal WorkWeb entry."""

import datetime as dt
import uuid

from playwright.sync_api import expect
from test_workweb_skills import skill_markdown
from test_workweb_ui import _serve_workweb, configure_fixture_model, wait_workweb_json
from test_workweb_ui import workweb_server as workweb_server
from test_workweb_ui import workweb_slow_server as workweb_slow_server

from omni.adapters.persistence.sqlite_access import sqlite_connection
from omni.adapters.platform.runtime.paths import InstancePaths
from omni.domain.contracts import BusinessError


def connect_schedules(page, server):
    origin, token = server
    agent = configure_fixture_model(page, origin, token)[0]
    page.goto(origin)
    expect(page.locator("#connection-status")).to_have_text("已连接实例")
    page.locator("#open-tools").click()
    expect(page.locator("#schedule-section")).to_be_visible()
    return f"{origin}/api/v1/agents/{agent['id']}/schedules", {"Authorization": f"Bearer {token}"}


def create_once(page, base, headers, name):
    start = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=2)).isoformat()
    response = page.request.post(
        base,
        headers=headers,
        data={
            "name": name,
            "enabled": True,
            "value": {
                "kind": "once",
                "timezone": "UTC",
                "expression": "",
                "start_at": start,
                "prompt": "运行等待测试",
            },
        },
    )
    assert response.ok, response.text()
    page.locator("#open-tools").click()
    page.locator("#schedule-list li", has_text=name).get_by_role("button", name="历史").click()
    return base + "/" + response.json()["id"]


def test_proactive_rule_requires_confirmation_and_reads_back_the_saved_revision(ui_browser, workweb_server):
    with ui_browser.new_context(viewport={"width": 390, "height": 844}) as context:
        page = context.new_page()
        base, headers = connect_schedules(page, workweb_server)
        created = page.request.post(
            base,
            headers=headers,
            data={
                "name": "主动规则目标",
                "enabled": False,
                "value": {"kind": "cron", "timezone": "UTC", "expression": "15 9 * * *", "prompt": "整理资料"},
            },
        )
        assert created.ok, created.text()
        key = "schedule:" + created.json()["id"]
        rules_endpoint = base.removesuffix("/schedules") + "/omniweave/rules"
        page.locator("#open-tools").click()
        row = page.locator("#schedule-list li", has_text="主动规则目标")
        row.get_by_role("button", name="主动规则").click()
        expect(page.locator("#proactive-rule-key")).to_have_value(key)
        page.locator("#proactive-rule-mode").select_option("observe")
        submit = page.get_by_role("button", name="核对并保存")
        submit.click()
        expect(page.locator("#proactive-rule-cancel")).to_be_focused()
        page.locator("#proactive-rule-cancel").click()
        assert page.request.get(rules_endpoint, headers=headers).json()["items"] == []
        submit.click()
        with page.expect_response(lambda item: item.url == rules_endpoint and item.request.method == "PUT") as write:
            page.locator("#proactive-rule-apply").click()
        assert write.value.ok, write.value.text()
        saved = write.value.json()
        expect(page.locator("#proactive-rules-status")).to_have_text(f"已保存并回读规则修订 {saved['revision']}。")
        expect(page.locator("#proactive-rule-select")).to_have_value(saved["rule_id"])
        rows = page.request.get(rules_endpoint, headers=headers).json()["items"]
        assert [(rule["source_key"], rule["mode"], rule["revision"]) for rule in rows] == [
            (key, "observe", saved["revision"])
        ]


def test_schedule_types_timezone_and_revision_conflict(ui_browser, workweb_server):
    with ui_browser.new_context(viewport={"width": 390, "height": 844}) as context:
        page = context.new_page()
        base, headers = connect_schedules(page, workweb_server)
        agent_base = base.removesuffix("/schedules")
        turn = page.request.post(
            agent_base + "/turns", headers=headers, data={"message": "供定时计划选用的会话", "key": "schedule-session"}
        )
        assert turn.ok, turn.text()
        sessions = wait_workweb_json(
            page.request, agent_base + "/sessions", headers, lambda value: bool(value["items"])
        )
        session_id = sessions["items"][0]["id"]
        upstream = page.request.post(
            base,
            headers=headers,
            data={
                "name": "上游资料",
                "enabled": False,
                "value": {"kind": "cron", "timezone": "UTC", "expression": "15 9 * * *", "prompt": "整理资料"},
            },
        )
        assert upstream.ok, upstream.text()
        upstream_id = upstream.json()["id"]
        skill = page.request.post(
            agent_base + "/skills",
            headers=headers,
            data={"content": skill_markdown("schedule-check"), "skill_id": None, "revision": 0},
        )
        assert skill.ok, skill.text()
        skill_id = skill.json()["id"]
        skill_path = agent_base + "/skills/" + skill_id
        details = page.request.get(skill_path, headers=headers).json()
        enabled = page.request.put(
            skill_path + "/state",
            headers=headers,
            data={
                "revision": details["revision"],
                "revision_id": details["revision_id"],
                "manifest_sha256": details["manifest_sha256"],
                "state": "enabled",
            },
        )
        assert enabled.ok, enabled.text()
        for kind, field, value, label in [
            ("once", "#schedule-start", "2040-08-16T12:00:00+09:00", "单次提醒"),
            ("interval", "#schedule-interval", "90", "九十秒检查"),
            ("cron", "#schedule-expression", "*/17 8-10 * * 1-5", "工作日规则"),
        ]:
            page.locator("#schedule-add").click()
            page.locator("#schedule-kind").select_option(kind)
            page.locator("#schedule-name").fill(label)
            page.locator("#schedule-timezone").fill("Asia/Tokyo")
            page.locator(field).fill(value)
            page.locator("#schedule-prompt").fill("核对计划和当前进度")
            if kind == "once":
                page.locator("#schedule-execution summary").click()
                page.locator("#schedule-session").select_option(session_id)
                page.locator("#schedule-skills").select_option(skill_id)
                page.locator("#schedule-context").select_option(upstream_id)
                page.locator("#schedule-continuity").check()
            page.locator("#schedule-create").click()
            expect(page.locator("#schedule-status")).to_contain_text(f"已创建「{label}」")
            row = page.locator("#schedule-list li", has_text=label)
            row.get_by_role("button", name="编辑", exact=True).click()
            expect(page.locator("#schedule-kind")).to_have_value(kind)
            expect(page.locator("#schedule-timezone")).to_have_value("Asia/Tokyo")
            if kind == "once":
                expect(page.locator(field)).to_have_value("2040-08-16T03:00:00.000000+00:00")
                expect(page.locator("#schedule-session")).to_have_value(session_id)
                expect(page.locator("#schedule-skills")).to_have_values([skill_id])
                expect(page.locator("#schedule-context")).to_have_values([upstream_id])
                expect(page.locator("#schedule-continuity")).to_be_checked()
            else:
                expect(page.locator(field)).to_have_value(value)
            page.get_by_role("button", name="取消", exact=True).click()

        rows = page.request.get(base, headers=headers).json()["items"]
        saved = {row["value"]["kind"]: row for row in rows if row["id"] != upstream_id}
        assert {kind: row["value"]["timezone"] for kind, row in saved.items()} == {
            "once": "Asia/Tokyo",
            "interval": "Asia/Tokyo",
            "cron": "Asia/Tokyo",
        }
        assert saved["interval"]["value"]["interval_seconds"] == 90
        execution = saved["once"]["value"]
        assert execution["session_id"] == session_id
        assert execution["skills"] == [skill_id]
        assert execution["context_from"] == [upstream_id]
        assert execution["continuity"] is True
        assert all(not row["enabled"] for row in rows)

        existing = saved["cron"]
        path = base + "/" + existing["id"]
        page.locator("#schedule-list li", has_text="工作日规则").get_by_role("button", name="编辑").click()
        page.locator("#schedule-prompt").fill("修改后保留的草稿")
        rival = page.request.put(
            path,
            headers=headers,
            data={
                "name": existing["name"],
                "enabled": False,
                "revision": existing["revision"],
                "value": {**existing["value"], "continuity": True},
            },
        )
        assert rival.ok, rival.text()
        page.locator("#schedule-create").click()
        expect(page.locator("#schedule-dialog-status")).to_contain_text("草稿仍在")
        expect(page.locator("#schedule-prompt")).to_have_value("修改后保留的草稿")
        page.locator("#schedule-create").click()
        expect(page.locator("#schedule-dialog")).to_be_hidden()
        updated = page.request.get(path, headers=headers).json()
        assert updated["value"]["continuity"] is True
        assert updated["value"]["prompt"] == "修改后保留的草稿"


def test_schedule_history_crosses_a_cursor_and_retains_archived_rows(ui_browser, workweb_server, tmp_path):
    with ui_browser.new_context() as context:
        page = context.new_page()
        base, headers = connect_schedules(page, workweb_server)
        fields = {
            "name": "修订追踪",
            "enabled": False,
            "value": {"kind": "cron", "timezone": "UTC", "expression": "0 8 * * *", "prompt": "回读"},
        }
        response = page.request.post(base, headers=headers, data=fields)
        assert response.ok, response.text()
        schedule_id = response.json()["id"]
        path = base + "/" + schedule_id
        for revision in range(1, 21):
            response = page.request.put(
                path, headers=headers, data={**fields, "revision": revision, "name": f"修订追踪 {revision + 1}"}
            )
            assert response.ok, response.text()
        # Supply historical occurrences without advancing the live scheduler by 21 days.
        db_path = InstancePaths.resolve(tmp_path).database
        with sqlite_connection(db_path, read_only=False) as database:
            revision_id, agent_id = database.execute(
                "SELECT id, agent_id FROM schedule_revisions WHERE schedule_id = ? AND revision = 21", (schedule_id,)
            ).fetchone()
            database.executemany(
                """INSERT INTO occurrences
                   (id, agent_id, created_at, schedule_id, revision_id, sequence, scheduled_at,
                    local_time, state, error_code, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'cancelled', '', ?)""",
                [
                    (str(uuid.uuid4()), agent_id, stamp, schedule_id, revision_id, sequence, stamp, stamp, stamp)
                    for sequence in range(1, 22)
                    for stamp in [f"2024-01-{sequence:02}T08:00:00.000000+00:00"]
                ],
            )
        archived = page.request.delete(path + "?revision=21", headers=headers)
        assert archived.ok, archived.text()
        page.locator("#schedule-archived").check()
        row = page.locator("#schedule-list li", has_text="修订追踪 21")
        expect(row).to_contain_text("已归档")
        expect(row.get_by_role("button", name="编辑")).to_have_count(0)
        row.get_by_role("button", name="历史").click()
        history = page.locator("#schedule-history-list li")
        expect(history).to_have_count(20)
        page.locator("#schedule-history-more").click()
        expect(history.last).to_contain_text("修订 21")
        expect(history).to_have_count(21)
        expect(page.locator("#schedule-history-more")).to_be_hidden()
        occurrences = page.locator("#schedule-occurrence-list li")
        expect(occurrences).to_have_count(20)
        page.locator("#schedule-occurrence-more").click()
        expect(occurrences.last).to_contain_text("第 21 次")
        expect(occurrences).to_have_count(21)
        expect(page.locator("#schedule-occurrence-more")).to_be_hidden()


def test_schedule_cancels_the_exact_live_occurrence(ui_browser, workweb_slow_server):
    with ui_browser.new_context() as context:
        page = context.new_page()
        base, headers = connect_schedules(page, workweb_slow_server)
        path = create_once(page, base, headers, "等待取消的单次计划")
        wait_workweb_json(page.request, path + "/occurrences", headers, lambda value: bool(value["items"]))
        page.locator("#schedule-occurrence-refresh").click()
        entry = page.locator("#schedule-occurrence-list li", has_text="第 1 次")
        entry.get_by_role("button", name="取消本次").click()
        dialog = page.locator("#schedule-occurrence-confirm")
        expect(dialog.get_by_role("button", name="返回")).to_be_focused()
        with page.expect_response(
            lambda item: item.request.method == "POST" and item.url.endswith("/cancel")
        ) as cancel:
            dialog.get_by_role("button", name="确认取消").click()
        assert cancel.value.ok, cancel.value.text()
        expect(page.locator("#schedule-occurrence-action-status")).to_contain_text("取消请求已受理")


class UncertainModel:
    async def complete(self, messages, tools, settings):
        raise BusinessError("fixture_outcome_unknown", "Fixture lost the provider result", status=502)


def test_schedule_review_uses_the_live_blocker_and_preserves_the_occurrence(ui_browser, tmp_path):
    with _serve_workweb(tmp_path, UncertainModel()) as server, ui_browser.new_context() as context:
        page = context.new_page()
        base, headers = connect_schedules(page, server)
        path = create_once(page, base, headers, "等待核查的单次计划")
        observed = wait_workweb_json(
            page.request, path, headers, lambda value: (value["blocker"] or {}).get("reason") == "unknown"
        )
        blocker = observed["blocker"]
        page.locator("#schedule-occurrence-refresh").click()
        page.locator("#schedule-review").click()
        dialog = page.locator("#schedule-occurrence-confirm")
        expect(dialog).to_contain_text(blocker["run_id"])
        with page.expect_response(lambda item: item.url == path + "/review") as pending:
            dialog.get_by_role("button", name="已核查，允许后续调度").click()
        assert pending.value.ok, pending.value.text()
        assert pending.value.request.post_data_json == {
            "occurrence_id": blocker["id"],
            "fingerprint": blocker["fingerprint"],
        }
        expect(page.locator("#schedule-occurrence-action-status")).to_have_text("已记录核查，旧结果继续保留。")
        expect(page.locator("#schedule-review")).to_be_hidden()
        restored = page.request.get(path, headers=headers).json()
        assert restored["blocker"] is None
        assert restored["progress"]["reviewed_sequence"] == blocker["sequence"]
        rows = page.request.get(path + "/occurrences", headers=headers).json()["items"]
        assert [(row["id"], row["run_state"]) for row in rows] == [(blocker["id"], "failed")]
