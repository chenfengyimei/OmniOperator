"""W04.3 本地发送队列的浏览器验收：失败入队、显式重发复用原幂等键。

发送遇到网络类失败（503）时消息存进本地队列（原文本、原档位、原幂等键），
队列条显示条数与预览；解除拦截后点「发送下一条」，第二次请求携带与第一次
完全相同的幂等键（重试不重复提交），成功后队列清空、回复正常出现。

静态 ``/ui/`` 只演示界面；队列往返必须用隔离实例与注入模型验。
"""

from __future__ import annotations

from playwright.sync_api import expect

from test_workweb_ui import configure_fixture_model, workweb_server  # noqa: F401 - fixtures


def test_failed_send_enqueues_and_explicit_retry_reuses_the_key(ui_browser, workweb_server):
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

        sent = []
        fail = {"on": True}

        def handle_turn(route):
            body = route.request.post_data_json
            sent.append(body)
            if fail["on"]:
                route.fulfill(status=503, json={"error": {"code": "overloaded", "message": "busy"}})
            else:
                route.continue_()

        page.route("**/api/v1/agents/*/turns", handle_turn)

        page.locator("#draft").fill("这条先进队列")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#queue-strip")).to_be_visible()
        expect(page.locator("#queue-count")).to_have_text("输入队列 · 1 条（本地草稿，未提交）")
        expect(page.locator("#queue-item, .queue-item").first).to_contain_text("这条先进队列")
        expect(page.locator(".queue-state").first).to_have_text("待发送")
        expect(page.locator("#composer-status")).to_contain_text("已存入本地队列")
        assert len(sent) == 1 and sent[0]["message"] == "这条先进队列"
        first_key = sent[0]["key"]

        # 解除拦截，显式重发：同一条消息、同一个幂等键。
        fail["on"] = False
        page.locator("#queue-send").click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
        assert len(sent) == 2 and sent[1]["message"] == "这条先进队列"
        assert sent[1]["key"] == first_key, "重试必须复用原幂等键"
        expect(page.locator("#queue-strip")).to_be_hidden()
    finally:
        context.close()
