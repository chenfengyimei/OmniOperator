"""W03.3 的浏览器验收：从工作页返回主会话，焦点、草稿与阅读锚点都还在。

离开主会话前最后聚焦的元素（含输入中的草稿）在从任何工作页返回后恢复；
移动端（390px）走抽屉往返同样成立，长对话的阅读位置一并恢复。

静态 ``/ui/`` 只演示界面；往返行为必须用隔离实例与注入模型验。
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


def test_desktop_return_restores_focus_and_draft(ui_browser, workweb_server):
    """焦点停在草稿输入框时进审批再返回，焦点与草稿逐字恢复。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        _connect(page, origin, token)

        page.locator("#draft").fill("回来时我还在这里")
        expect(page.locator("#draft")).to_be_focused()

        navigation = page.get_by_role("navigation", name="工作区")
        navigation.get_by_role("button", name="审批", exact=True).click()
        expect(page.locator("#session-title")).to_have_text("审批")

        navigation.get_by_role("button", name="主会话", exact=True).click()
        expect(page.locator("#session-title")).not_to_have_text("审批")
        expect(page.locator("#draft")).to_be_focused()
        expect(page.locator("#draft")).to_have_value("回来时我还在这里")
    finally:
        context.close()


def test_mobile_roundtrip_keeps_focus_draft_and_reading_spot(ui_browser, workweb_server):
    """390px 抽屉往返：焦点、草稿与阅读位置都恢复，抽屉自动收起。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        _connect(page, origin, token)

        page.locator("#draft").fill("手机上写到一半")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")

        # 造长对话并滚离底部，留一个需要恢复的阅读位置。
        page.locator("#thread-log").evaluate(
            "node => { const pad = document.createElement('div');"
            " pad.style.height = '1200px'; pad.dataset.visualPad = 'yes';"
            " node.prepend(pad); }"
        )
        page.locator("#messages").evaluate("node => { node.scrollTop = 160; }")
        page.locator("#draft").fill("手机上写到一半（还没发）")
        expect(page.locator("#draft")).to_be_focused()

        page.locator("#open-sessions").click()
        expect(page.locator("#sessions-pane")).to_be_visible()
        page.get_by_role("navigation", name="工作区").get_by_role(
            "button", name="审批", exact=True
        ).click()
        expect(page.locator("#session-title")).to_have_text("审批")
        expect(page.locator("#sessions-pane")).to_be_hidden()

        page.locator("#open-sessions").click()
        page.get_by_role("navigation", name="工作区").get_by_role(
            "button", name="主会话", exact=True
        ).click()
        expect(page.locator("#session-title")).not_to_have_text("审批")
        expect(page.locator("#sessions-pane")).to_be_hidden()
        expect(page.locator("#draft")).to_be_focused()
        expect(page.locator("#draft")).to_have_value("手机上写到一半（还没发）")
        assert page.locator("#messages").evaluate("node => node.scrollTop") == 160
    finally:
        context.close()
