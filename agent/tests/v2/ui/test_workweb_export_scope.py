"""W04.4 paged history and complete export, with an explicit fallback for older instances."""

from __future__ import annotations

import uuid

from playwright.sync_api import expect

from test_workweb_ui import configure_fixture_model, wait_api_run
from test_workweb_ui import workweb_server as workweb_server


def _export(page, menu):
    with page.expect_download() as pending:
        menu.click()
        page.get_by_role("menuitem", name="导出会话消息").click()
    return pending.value.path().read_text(encoding="utf-8")


def test_history_pages_export_and_erasure_use_the_real_scoped_api(ui_browser, workweb_server):
    origin, token = workweb_server
    with ui_browser.new_context(viewport={"width": 1440, "height": 900}) as context:
        page = context.new_page()
        agent = configure_fixture_model(page, origin, token)[0]
        headers = {"Authorization": "Bearer " + token}
        base = f"{origin}/api/v1/agents/{agent['id']}"
        session = None
        for turn in range(1, 28):
            response = page.request.post(
                base + "/turns",
                headers=headers,
                data={
                    "session_id": session,
                    "key": f"history-turn-{turn}",
                    "message": f"档案回合 {turn} 的问题",
                },
            )
            assert response.ok, response.text()
            receipt = response.json()
            session = receipt["session_id"]
            wait_api_run(page, base, headers, receipt["run_id"], {"succeeded"})

        session_path = f"{base}/sessions/{session}"
        named = page.request.put(session_path, headers=headers, data={"title": "历史分页验收"})
        assert named.ok
        path = session_path + "/messages"
        previous = page.request.get(path, headers=headers).json()
        assert set(previous) == {"items"} and len(previous["items"]) == 50
        latest = page.request.get(path + "?limit=50", headers=headers).json()
        assert len(latest["items"]) == 50 and latest["next_before"]
        cursor = f"limit=50&before={latest['next_before']}&erasure_count={latest['erasure_count']}"
        earlier = page.request.get(path + "?" + cursor, headers=headers).json()
        assert len(earlier["items"]) == 4 and earlier["next_before"] is None
        assert len({row["id"] for row in earlier["items"] + latest["items"]}) == 54
        foreign = page.request.get(path.replace(agent["id"], str(uuid.uuid4())) + "?" + cursor, headers=headers)
        assert foreign.status == 404

        page.goto(origin)
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        session_row = page.locator("#session-list li", has_text="历史分页验收")
        menu = session_row.locator(".session-more")
        expect(page.locator("#thread-log .message-user")).to_have_count(25)
        expect(page.locator("#thread-log")).not_to_contain_text("档案回合 1 的问题")
        full = _export(page, menu)
        assert "导出全部 54 条可读取消息。" in full
        assert all(full.count(f"档案回合 {turn} 的问题") == 1 for turn in (1, 2, 27))
        expect(page.locator("#thread-log .message-user")).to_have_count(25)
        page.locator("#thread-history-more").click()
        expect(page.locator("#thread-log .message-user")).to_have_count(27)
        expect(page.locator("#thread-log .message-user").first).to_contain_text("档案回合 1 的问题")
        expect(page.locator("#thread-history-more")).to_be_hidden()

        erased = page.request.delete(base + "/messages/" + earlier["items"][0]["id"], headers=headers)
        assert erased.ok, erased.text()
        stale = page.request.get(path + "?" + cursor, headers=headers)
        assert stale.status == 409 and stale.json()["error"]["code"] == "message_history_changed"
        cleaned = _export(page, menu)
        assert "导出全部 53 条可读取消息。" in cleaned
        assert "档案回合 1 的问题" not in cleaned and cleaned.count("档案回合 2 的问题") == 1


def test_export_from_older_instance_reports_only_its_returned_window(ui_browser, workweb_server):
    origin, token = workweb_server
    with ui_browser.new_context() as context:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.goto(origin)
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        rows = [
            {
                "id": f"fixture-{i}",
                "role": "user" if i % 2 else "assistant",
                "content": f"旧实例第 {i} 条",
                "created_at": "2026-12-01T09:00:00+08:00",
            }
            for i in range(1, 51)
        ]
        page.route("**/api/v1/agents/*/sessions/*/messages*", lambda route: route.fulfill(json={"items": rows}))
        page.locator("#draft").fill("建立旧实例测试会话")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-user")).to_have_count(25)
        body = _export(page, page.locator("#session-list .session-more").first)
        assert "导出当前实例返回的 50 条消息。当前实例没有提供完整历史读取。" in body
        assert body.count("旧实例第 1 条") == body.count("旧实例第 50 条") == 1
        expect(page.locator("#thread-history-more")).to_be_hidden()
