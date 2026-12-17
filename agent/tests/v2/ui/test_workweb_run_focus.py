"""W03.2 运行凸显的浏览器验收：滚离底部时按钮先回答「正在处理」。

用路由拦截把运行列表保持为「有一项 running」，避免真实慢运行在本机
readonly 抖动下提前死亡：滚上去看历史时按钮亮起「正在处理 · 回到最新」；
回到底部按钮隐藏（live 气泡本身就在视野里）；拦截解除、轮询刷新后按钮
恢复为普通的「回到最新」。

静态 ``/ui/`` 只演示界面；运行状态必须用隔离实例与注入模型验。
"""

from __future__ import annotations

from playwright.sync_api import expect

from test_workweb_ui import configure_fixture_model, workweb_server  # noqa: F401 - fixtures


def _connect(page, origin, token):
    page.goto(f"{origin}/workweb/")
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#owner-token").fill(token)
    page.locator("#connect").click()
    expect(page.locator("#connection-status")).to_have_text("已连接实例")


def test_scrolling_away_highlights_a_working_run(ui_browser, workweb_server):
    """滚离底部时按钮亮起运行状态，回到底部隐藏，运行列表恢复后恢复普通文本。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1000, "height": 600})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        _connect(page, origin, token)
        page.locator("#draft").fill("看看滚动时的运行摘要")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-user")).to_be_visible()

        # 会话由首条消息创建；之后把运行列表保持为「有一项 running」。
        sessions = page.request.get(base + "/sessions", headers=headers).json()["items"]
        session_id = sessions[0]["id"]

        def patch_runs(route):
            try:
                response = route.fetch()
            except Exception:
                return
            data = response.json()
            items = list(data.get("items", []))
            items.append(
                {
                    "id": "visual-running-run",
                    "session_id": session_id,
                    "state": "running",
                    "input_message_id": "visual-input",
                    "created_at": "2026-12-01T10:00:00+08:00",
                }
            )
            try:
                route.fulfill(response=response, json={"items": items})
            except Exception:
                # The page may have unregistered or closed this route while a poll was in flight.
                return

        page.route("**/api/v1/agents/*/runs", patch_runs)

        # 长对话才滚动得出：注入一段占位历史让 thread-log 溢出。
        page.locator("#thread-log").evaluate(
            "node => { const pad = document.createElement('div');"
            " pad.style.height = '900px'; pad.dataset.visualPad = 'yes';"
            " node.prepend(pad); }"
        )
        page.locator("#messages").evaluate("node => { node.scrollTop = 0; }")
        expect(page.locator("#jump-latest")).to_be_visible()
        expect(page.locator("#jump-latest")).to_have_text("正在处理 · 回到最新")
        assert page.locator("#jump-latest").get_attribute("data-working") == "true"

        page.locator("#jump-latest").click()
        expect(page.locator("#jump-latest")).to_be_hidden()

        # 解除拦截后轮询会读到真实的运行列表（空），按钮恢复普通文本。
        page.unroute("**/api/v1/agents/*/runs")
        expect(page.locator("#jump-latest")).to_have_text("回到最新", timeout=60000)
        assert page.locator("#jump-latest").get_attribute("data-working") == "false"
    finally:
        context.close()
