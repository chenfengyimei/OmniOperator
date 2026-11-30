"""W04.5 历史擦除（消息遗忘）的浏览器验收：确认后原文删除、重开回读为空。

每条消息的脚注提供「遗忘」入口；原生对话框明示删除会清除关联记忆与摘要、
停用本会话已有历史上下文（对齐旧工作台语义）。确认后调
``DELETE /agents/{id}/messages/{message_id}``，重载会话后该消息消失；
重新连接并回读，被遗忘的消息不再出现。

静态 ``/ui/`` 只演示界面；真实删除必须用隔离实例验。
"""

from __future__ import annotations

from playwright.sync_api import expect

from test_workweb_ui import configure_fixture_model, workweb_server  # noqa: F401 - fixtures


def test_erase_message_removes_it_and_survives_a_reload(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill(token)
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")

        page.locator("#draft").fill("帮我看这段会话的遗忘行为")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-user")).to_have_count(1)
        # 等真实入库的回复（message-live 是进行中卡片，不算）；run 死亡 flake 下会在此超时。
        expect(page.locator("#thread-log .message-assistant:not(.message-live)")).to_have_count(1)

        # 遗忘用户消息：对话框明示后果，确认后原文消失。
        page.locator("#thread-log .message-user .message-erase").click()
        dialog = page.locator("#erase-dialog")
        expect(dialog).to_be_visible()
        expect(page.locator("#erase-copy")).to_contain_text("帮我看这段会话的遗忘行为")
        expect(dialog).to_contain_text("清除关联记忆和摘要")
        expect(dialog).to_contain_text("停用本会话已有的历史上下文")
        page.locator("#erase-confirm").click()
        expect(dialog).to_be_hidden()
        expect(page.locator("#thread-log .message-user")).to_have_count(0)
        expect(page.locator("#thread-log .message-assistant")).to_have_count(1)
        expect(page.locator("#session-notice")).to_contain_text("已遗忘")

        # 遗忘助手回复：取消路径先验证，再真正删除。
        page.locator("#thread-log .message-assistant .message-erase").click()
        expect(dialog).to_be_visible()
        page.locator("#erase-cancel").click()
        expect(dialog).to_be_hidden()
        expect(page.locator("#thread-log .message-assistant")).to_have_count(1)
        page.locator("#thread-log .message-assistant .message-erase").click()
        page.locator("#erase-confirm").click()
        expect(dialog).to_be_hidden()
        expect(page.locator("#thread-log .message-assistant")).to_have_count(0)
        expect(page.locator("#messages-empty")).to_be_visible()

        # 重开回读：被遗忘的消息不再出现。
        page.reload()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#thread-log .message-user")).to_have_count(0)
        expect(page.locator("#thread-log .message-assistant")).to_have_count(0)
        expect(page.locator("#messages-empty")).to_be_visible()
    finally:
        context.close()


def test_erase_dialog_cancel_keeps_the_message_and_errors_reported(ui_browser, workweb_server):
    """对话框取消保留原文；401 断连路径直接关闭并回连接门。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill(token)
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")

        page.locator("#draft").fill("取消路径验收")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-user")).to_have_count(1)
        expect(page.locator("#thread-log .message-assistant:not(.message-live)")).to_have_count(1)

        # 服务端拒绝（404 已不存在）：对话框内明示，原文保留。
        def erase_missing(route):
            assert route.request.method == "DELETE"
            route.fulfill(status=404, json={"error": {"code": "not_found", "message": "gone"}})

        page.route("**/api/v1/agents/*/messages/*", erase_missing)
        page.locator("#thread-log .message-user .message-erase").click()
        page.locator("#erase-confirm").click()
        expect(page.locator("#erase-status")).to_contain_text("未能遗忘")
        expect(page.locator("#thread-log .message-user")).to_have_count(1)
        page.locator("#erase-cancel").click()

        # 401：对话框关闭并回到连接失效状态。
        def erase_unauth(route):
            route.fulfill(status=401, json={"error": {"code": "unauthorized", "message": "expired"}})

        page.unroute("**/api/v1/agents/*/messages/*")
        page.route("**/api/v1/agents/*/messages/*", erase_unauth)
        page.locator("#thread-log .message-user .message-erase").click()
        page.locator("#erase-confirm").click()
        expect(page.locator("#erase-dialog")).to_be_hidden()
        expect(page.locator("#connection-status")).to_have_text("未连接")
    finally:
        context.close()
