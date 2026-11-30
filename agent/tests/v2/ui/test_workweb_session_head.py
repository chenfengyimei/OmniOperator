"""W03.1 的浏览器验收：工具页页头换成业务标题，返回主会话欢迎语与阅读位置还在。

进入工作页之前，页头 h1 是会话欢迎语；进入之后页头先回答「这里是什么」。
从侧栏或目录进入都一样；返回主会话时欢迎语恢复，之前的阅读位置不丢。

静态 ``/ui/`` 只演示界面；页头切换与回读必须用隔离实例和注入模型验。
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


def test_side_navigation_swaps_head_for_business_title_and_back(ui_browser, workweb_server):
    """侧栏进工作页页头显示业务标题，返回主会话欢迎语恢复、输入框可用。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1000, "height": 700})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        _connect(page, origin, token)

        page.locator("#draft").fill("看这段会话的页头行为")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")

        welcome = page.locator("#session-title").inner_text()
        assert welcome, "连接后的主会话页头应该有欢迎语"
        assert welcome != "审批"

        navigation = page.get_by_role("navigation", name="工作区")
        navigation.get_by_role("button", name="审批", exact=True).click()
        expect(page.locator("#session-title")).to_have_text("审批")
        expect(page.locator("#view-location")).to_have_text("审批")

        navigation.get_by_role("button", name="任务", exact=True).click()
        expect(page.locator("#session-title")).to_have_text("任务")
        expect(page.locator("#view-location")).to_have_text("任务")

        navigation.get_by_role("button", name="主会话", exact=True).click()
        expect(page.locator("#session-title")).to_have_text(welcome)
        expect(page.locator("#view-location")).to_have_text("主会话")
        expect(page.locator("#draft")).to_be_visible()
    finally:
        context.close()


def test_directory_entry_keeps_head_on_business_title_then_restores(ui_browser, workweb_server):
    """从目录进入面板时页头跟随业务标题，回主会话恢复欢迎语。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        _connect(page, origin, token)
        page.locator("#draft").fill("目录页头也验收一下")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
        welcome = page.locator("#session-title").inner_text()

        page.get_by_role("button", name="全部功能", exact=True).click()
        expect(page.locator("#session-title")).to_have_text("全部功能")

        page.locator("#directory-search").fill("运行")
        entry = page.locator("#directory-groups").get_by_role("button", name="运行列表与事件")
        entry.click()
        expect(page.locator("#directory-detail")).to_be_visible()
        page.locator("#directory-detail").get_by_role("button", name="进入面板").click()
        expect(page.locator("#session-title")).to_have_text("工作进展")
        expect(page.locator("#view-location")).to_have_text("工作进展")

        page.get_by_role("navigation", name="工作区").get_by_role(
            "button", name="主会话", exact=True
        ).click()
        expect(page.locator("#session-title")).to_have_text(welcome)
    finally:
        context.close()
