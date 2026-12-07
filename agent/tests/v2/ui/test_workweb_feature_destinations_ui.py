"""W01.3 的浏览器验收：目录里的每条都要真能抵达。

W01.3 把目录从「登记并呈现」推到「能实际抵达」。这里用真实实例验三件事：

- 原生条目点「进入面板」后真的切到对应面板，并把焦点落在承诺的控件上；
- 旧页条目的链接指向旧壳能消费的页 ID，旧壳连上实例后真的停在该页；
- 离线与待合同条目在详情里写明条件、核对方式、原因与可用下一步。

静态 ``/ui/`` 只演示界面，抵达必须用隔离实例与旧壳一起验。
"""

from __future__ import annotations

import json
import re

import pytest
from omni_test_support.paths import REPOSITORY_ROOT as REPOSITORY_ROOT
from playwright.sync_api import expect
from test_workweb_ui import configure_fixture_model  # noqa: F401 - fixtures
from test_workweb_ui import workweb_server as workweb_server

LEGACY_HTML = REPOSITORY_ROOT / "web/ui/v2/index.html"
DIRECTORY = REPOSITORY_ROOT / "WorkWeb/ui/feature-directory.json"


def legacy_navigation() -> set[str]:
    html = LEGACY_HTML.read_text(encoding="utf-8")
    return set(re.findall(r'<button[^>]*data-page="([a-z-]+)"', html))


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


def test_the_old_shell_opens_the_page_the_directory_points_at(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"{origin}/#page=skills")
        expect(page).to_have_url(f"{origin}/v2/#page=skills")
        page.locator("#token").fill(token)
        page.locator("#connect button[type=submit]").click()
        expect(page.locator("#skills")).to_be_visible()
        expect(page.locator("#page-title")).to_have_text("技能")
        assert page.evaluate("document.body.dataset.page") == "skills"
        assert not errors
    finally:
        context.close()


def test_the_old_shell_stays_on_chat_for_an_unknown_page(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"{origin}/?page=not-a-real-page")
        page.locator("#token").fill(token)
        page.locator("#connect button[type=submit]").click()
        expect(page.locator("#chat")).to_be_visible()
        expect(page.locator("#skills")).to_be_hidden()
        assert page.evaluate("document.body.dataset.page") == "chat"
        assert not errors
    finally:
        context.close()


def test_every_legacy_destination_names_a_page_the_old_shell_can_open(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        connect_workbench(page, origin, token)
        page.locator("#open-directory").click()
        navigation = legacy_navigation()
        catalog = json.loads(DIRECTORY.read_text(encoding="utf-8"))
        promised = {
            row["id"]: row["destination"]["page"]
            for row in catalog["features"]
            if row["destination"]["kind"] == "legacy"
        }
        seen = {}
        for row in page.locator("[data-feature]").all():
            feature_id = row.get_attribute("data-feature")
            row.click()
            link = page.locator(".directory-destination a")
            if not link.count():
                continue
            href = link.get_attribute("href") or ""
            match = re.fullmatch(r"/v2/\?page=([a-z-]+)", href)
            assert match, f"{feature_id} 的旧页链接不是可定位的页：{href}"
            assert match.group(1) in navigation, f"{feature_id} 指向旧壳没有的页：{href}"
            seen[feature_id] = match.group(1)
        assert seen == promised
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
