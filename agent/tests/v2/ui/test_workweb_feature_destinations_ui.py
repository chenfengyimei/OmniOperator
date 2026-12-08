"""Verify that WorkWeb features and archived bookmarks land on live controls."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect
from test_workweb_ui import configure_fixture_model  # noqa: F401 - fixtures
from test_workweb_ui import workweb_server as workweb_server


def connect_workbench(page, origin: str, token: str) -> None:
    page.goto(f"{origin}/workweb/")
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#owner-token").fill(token)
    page.locator("#connect").click()
    expect(page.locator("#connection-status")).to_have_text("已连接实例")


def test_a_native_feature_opens_its_panel_and_focuses_the_control(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        connect_workbench(page, origin, token)
        page.locator("#open-directory").click()
        page.locator('[data-feature="chat.send"]').click()
        expect(page.locator("#directory-detail-title")).to_have_text("发送消息并发起回合")
        expect(page.locator(".directory-destination")).to_be_visible()
        page.locator(".directory-destination button").click()
        expect(page.locator("#view-location")).to_have_text("主会话")
        expect(page.locator("#draft")).to_be_focused()
        assert not errors
    finally:
        context.close()


def test_a_native_feature_opens_a_work_panel_and_focuses_its_control(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        connect_workbench(page, origin, token)
        page.locator("#open-directory").click()
        page.locator('[data-feature="schedules.list"]').click()
        expect(page.locator("#directory-detail-title")).to_have_text("计划列表")
        page.locator(".directory-destination button").click()
        expect(page.locator("#view-location")).to_have_text("工具与文件")
        expect(page.locator("#schedule-section")).to_be_visible()
        expect(page.locator("#schedule-add")).to_be_visible()
        assert not errors
    finally:
        context.close()


def test_a_provider_preset_reaches_workweb_and_keeps_the_model_fields_editable(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        connect_workbench(page, origin, token)
        page.locator("#open-directory").click()
        page.locator('[data-feature="models.template"]').click()
        expect(page.locator("#directory-detail-title")).to_have_text("供应商模型预置")
        page.locator(".directory-destination button").click()
        preset = page.locator("#model-provider")
        expect(preset).to_be_focused()
        preset.select_option("anthropic")
        expect(page.locator("#model-base-url")).to_have_value("https://api.anthropic.com")
        expect(page.locator("#model-identifier")).to_have_value(re.compile(r"^anthropic/"))
        page.locator("#model-identifier").fill("anthropic/fixture-alias")
        with page.expect_response(
            lambda item: item.request.method == "POST" and item.url.endswith("/configurations")
        ) as saved:
            page.locator("#model-create").click()
        assert saved.value.ok, saved.value.text()
        assert saved.value.request.post_data_json["value"]["model"] == "anthropic/fixture-alias"
        expect(page.locator("#model-dialog")).to_be_hidden()
        assert not errors
    finally:
        context.close()


def test_old_bookmarks_open_the_native_skills_panel(ui_browser, workweb_server):
    origin, _ = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        for bookmark in ("/#page=skills", "/v2/?page=skills", "/v1/?page=skills"):
            page.goto(origin + bookmark)
            expect(page).to_have_url(f"{origin}/workweb/#feature=skills.list")
            expect(page.locator("#connection-status")).to_have_text("已连接实例")
            expect(page.locator("#directory-detail-title")).to_be_visible()
            page.get_by_role("button", name="进入面板").click()
            expect(page.locator("#skill-section")).to_be_visible()
            expect(page.locator("#skill-section")).to_be_focused()
        assert not errors
    finally:
        context.close()


def test_unknown_bookmark_leaves_workweb_on_the_conversation(ui_browser, workweb_server):
    origin, _ = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        page.goto(f"{origin}/?page=not-a-real-page")
        expect(page).to_have_url(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#conversation-view")).to_be_visible()
        expect(page.locator("#skill-section")).to_be_hidden()
    finally:
        context.close()


def test_token_bookmark_and_owner_module_stay_in_workweb(ui_browser, workweb_server):
    origin, _ = workweb_server
    context = ui_browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        page = context.new_page()
        page.goto(f"{origin}/v2/#page=tokens")
        expect(page).to_have_url(f"{origin}/workweb/#feature=tokens.sessions")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        with page.expect_response(lambda response: "/workweb/panels/tokens.js" in response.url) as module:
            page.get_by_role("button", name="进入面板").click()
        assert module.value.ok
        expect(page.locator("#tokens-title")).to_be_visible()
        expect(page.locator('a[href^="/v2/"], a[href^="/v1/"]')).to_have_count(0)
    finally:
        context.close()


def test_an_offline_feature_states_its_conditions_and_how_to_check(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        connect_workbench(page, origin, token)
        page.locator("#open-directory").click()
        page.locator("#directory-search").fill("本机命令")
        page.locator('[data-feature="local.commands"]').click()
        detail = page.locator("#directory-detail-body")
        expect(detail).to_contain_text("怎么抵达")
        expect(detail).to_contain_text("操作条件：")
        expect(detail).to_contain_text("结果核对：")
        expect(detail).to_contain_text("python -m omni")
    finally:
        context.close()


def test_runtime_tools_destination_opens_the_pre_send_preview(ui_browser, workweb_server):
    """W22：动态工具已是原生入口，从目录进入同一份发送前可用工具面板。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        connect_workbench(page, origin, token)
        page.locator("#open-directory").click()
        page.locator('[data-feature="runtime_tools"]').click()
        detail = page.locator("#directory-detail-body")
        expect(detail).to_contain_text("怎么抵达")
        expect(detail).to_contain_text("主会话工具条")
        page.locator(".directory-destination button").click()
        dialog = page.locator("#runtime-tools-dialog")
        expect(dialog).to_be_visible()
        expect(page.locator("#runtime-tools-scope")).to_contain_text("作用域")
        expect(page.locator("#runtime-tools-list .runtime-tools-row")).not_to_have_count(0)
        page.get_by_role("button", name="关闭", exact=True).last.click()
        expect(dialog).to_be_hidden()
    finally:
        context.close()


@pytest.mark.parametrize("width", [1440, 390])
def test_the_destination_control_is_reachable_by_keyboard(ui_browser, workweb_server, width):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        connect_workbench(page, origin, token)
        page.locator("#open-directory").click()
        page.locator('[data-feature="chat.send"]').click()
        control = page.locator(".directory-destination button")
        expect(control).to_be_visible()
        control.focus()
        expect(control).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("#draft")).to_be_focused()
    finally:
        context.close()


def test_a_session_rename_reaches_the_panel_and_reads_back(ui_browser, workweb_server):
    """sessions.rename 的完整链路：目录 → 会话行菜单 → 行内改名 → 回读。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        configure_fixture_model(page, origin, token)
        connect_workbench(page, origin, token)

        # 从目录进入：native 条目的「进入面板」落在会话列表上
        page.locator("#open-directory").click()
        page.locator('[data-feature="sessions.rename"]').click()
        expect(page.locator("#directory-detail-title")).to_have_text("会话重命名")
        page.locator(".directory-destination button").click()
        expect(page.locator("#view-location")).to_have_text("主会话")
        expect(page.locator("#session-list")).to_be_visible()

        # 先发一条消息，确保会话列表至少有一行
        page.locator("#draft").fill("验收改名用的第一条消息")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#messages")).to_contain_text("验收改名用的第一条消息")

        # 会话行菜单 → 重命名 → 行内编辑（更多按钮 hover 才显示）
        row = page.locator("#session-list > li").first
        row.hover()
        row.locator(".session-more").click()
        expect(page.locator("#session-menu")).to_be_visible()
        page.get_by_role("menuitem", name="重命名").click()
        editor = page.locator(".session-rename")
        expect(editor).to_be_visible()
        editor.fill("验收改名·重命名链路")
        page.keyboard.press("Enter")
        expect(page.locator("#session-title")).to_have_text("验收改名·重命名链路")
        expect(page.locator("#session-list")).to_contain_text("验收改名·重命名链路")

        # 刷新后按原对象回读：标题从 GET /sessions 回来
        page.reload()
        connect_workbench(page, origin, token)
        expect(page.locator("#session-list")).to_contain_text("验收改名·重命名链路")
        assert not errors
    finally:
        context.close()
