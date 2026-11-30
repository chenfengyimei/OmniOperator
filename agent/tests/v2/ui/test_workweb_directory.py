"""WorkWeb「全部功能」目录的浏览器验收。

W01.2 的交付物是顶栏可见的「全部功能」入口、八组浏览、别名搜索和稳定的页内定位。
目录数据来自 ``WorkWeb/ui/feature-directory.json``，由
``agent/tests/v2/ui/test_workweb_feature_directory.py`` 守着；这里只验用户真的能
从主界面点进去、找得到、选得中、退得回。

静态 ``/ui/`` 只演示界面，本文件的目录行为不依赖业务写操作，因此用预览实例验收；
草稿与焦点恢复在隔离实例上再跑一遍。
"""

from __future__ import annotations

import functools
import http.server
import json
import re
import threading

import pytest
from playwright.sync_api import expect

from omni_test_support.paths import REPOSITORY_ROOT as REPOSITORY_ROOT

from test_workweb_ui import workweb_preview, workweb_server  # noqa: F401 - pytest fixtures

DIRECTORY = REPOSITORY_ROOT / "WorkWeb/ui/feature-directory.json"


class _ShellOnlyHandler(http.server.SimpleHTTPRequestHandler):
    """Serve the workbench shell without any instance behind it."""

    def log_message(self, format, *args):  # noqa: A002 - signature from stdlib
        pass

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if not path.startswith("/workweb/"):
            self.send_error(404)
            return
        self.path = path[len("/workweb") :] or "/"
        super().do_GET()


_broken = None


def broken_origin() -> str:
    """A same-origin shell whose instance never answers."""
    global _broken
    if _broken is None:
        handler = functools.partial(_ShellOnlyHandler, directory=str(REPOSITORY_ROOT / "WorkWeb/ui"))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        _broken = f"http://127.0.0.1:{server.server_address[1]}"
    return _broken


def directory_entries() -> list[dict]:
    import json

    return json.loads(DIRECTORY.read_text(encoding="utf-8"))["features"]


def test_the_catalog_publishes_the_groups_the_directory_shows():
    entries = directory_entries()
    groups = []
    for entry in entries:
        if entry["group"] not in groups:
            groups.append(entry["group"])
    assert len(groups) == 8
    assert all(entry["name"] and entry["aliases"] for entry in entries)


@pytest.mark.parametrize("width", [1440, 390])
def test_the_topbar_entry_opens_the_directory_and_browses_by_group(ui_browser, workweb_preview, width):
    origin = workweb_preview
    context = ui_browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"{origin}/ui/")
        entry = page.locator("#open-directory")
        expect(entry).to_be_visible()
        expect(entry).to_have_text(re.compile("全部功能"))
        label = entry.locator("span")
        box = label.bounding_box()
        assert box and box["width"] > 20, "手机上「全部功能」必须保留可见文字"

        entry.click()
        expect(page.locator("#work-title")).to_have_text("全部功能")
        expect(page.locator("#view-location")).to_have_text("全部功能")
        expect(page.locator("#work-title")).to_be_focused()
        expect(page.locator("#directory-section")).to_be_visible()
        groups = page.locator(".directory-group-title")
        expect(groups).to_have_count(8)
        expect(groups.first).to_have_text(re.compile("^会话与协作"))
        directory_count = len(json.loads(DIRECTORY.read_text(encoding="utf-8"))["features"])
        expect(page.locator("#directory-status")).to_contain_text(f"共 {directory_count} 项功能")
        assert page.url.endswith("#directory"), f"目录入口没有留下可定位的片段：{page.url}"
        assert not errors
    finally:
        context.close()


def test_a_feature_is_reachable_without_search_and_keeps_a_stable_anchor(ui_browser, workweb_preview):
    origin = workweb_preview
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"{origin}/ui/")
        page.locator("#open-directory").click()
        tools = page.locator(".directory-group", has=page.locator(".directory-group-title", has_text="工具与扩展"))
        expect(tools).to_be_visible()
        row = tools.locator('[data-feature="skills.enable"]')
        expect(row).to_be_visible()
        expect(row).to_have_text(re.compile("文本技能启用"))
        row.click()
        assert page.url.endswith("#feature=skills.enable"), page.url
        expect(page.locator("#directory-detail")).to_be_visible()
        expect(page.locator("#directory-detail-title")).to_have_text("文本技能启用")
        detail = page.locator("#directory-detail-body")
        expect(detail).to_contain_text("借用旧 V2 入口")
        expect(detail).to_contain_text("工具与扩展 → 文本技能")
        expect(detail).to_contain_text("提交启用决定")
        expect(page.locator("#directory-detail-title")).to_be_focused()
        assert not errors
    finally:
        context.close()


def test_alias_search_finds_a_feature_the_user_cannot_type_exactly(ui_browser, workweb_preview):
    origin = workweb_preview
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        page.goto(f"{origin}/ui/")
        page.locator("#open-directory").click()
        search = page.locator("#directory-search")
        search.fill("间隔计划")
        expect(page.locator("#directory-status")).to_contain_text("找到 1 项")
        expect(page.locator('[data-feature="schedules.create_interval"]')).to_be_visible()
        search.fill("android")
        expect(page.locator('[data-feature="android.access"]')).to_be_visible()
        expect(page.locator("#directory-status")).to_contain_text("找到")
        search.fill("找不到的功能")
        expect(page.locator("#directory-status")).to_contain_text("没有找到")
        expect(page.locator(".directory-group")).to_have_count(0)
    finally:
        context.close()


def test_back_forward_and_reload_reach_the_same_feature(ui_browser, workweb_preview):
    origin = workweb_preview
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        page.goto(f"{origin}/ui/")
        page.locator("#open-directory").click()
        page.locator('[data-feature="skills.enable"]').click()
        assert page.url.endswith("#feature=skills.enable"), page.url
        page.locator('[data-feature="skills.rollback"]').click()
        assert page.url.endswith("#feature=skills.rollback"), page.url
        expect(page.locator("#directory-detail-title")).to_have_text("文本技能回滚")

        page.go_back()
        assert page.url.endswith("#feature=skills.enable"), page.url
        expect(page.locator("#directory-detail-title")).to_have_text("文本技能启用")
        page.go_back()
        assert page.url.endswith("#directory"), page.url
        page.go_forward()
        assert page.url.endswith("#feature=skills.enable"), page.url
        expect(page.locator("#directory-detail-title")).to_have_text("文本技能启用")

        page.goto(f"{origin}/ui/#feature=skills.rollback")
        expect(page.locator("#work-title")).to_have_text("全部功能")
        expect(page.locator("#directory-detail-title")).to_have_text("文本技能回滚")
    finally:
        context.close()


def test_the_directory_stays_readable_when_the_instance_is_unreachable(ui_browser, workweb_preview):
    origin = workweb_preview
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"{broken_origin()}/workweb/")
        expect(page.locator("#connection-status")).not_to_have_text("已连接实例")
        page.locator("#open-directory").click()
        expect(page.locator("#work-title")).to_have_text("全部功能")
        expect(page.locator("#directory-notice")).to_be_visible()
        expect(page.locator("#directory-notice-text")).to_contain_text("全部功能目录")
        expect(page.locator("#directory-notice-action")).to_be_visible()
        expect(page.locator(".directory-group")).to_have_count(8)
        page.locator('[data-feature="skills.enable"]').click()
        expect(page.locator("#directory-detail-title")).to_have_text("文本技能启用")
        assert not errors
    finally:
        context.close()


@pytest.mark.parametrize("width", [1440, 390])
def test_returning_to_the_conversation_keeps_the_draft_and_the_focus(ui_browser, workweb_server, width):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill(token)
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#draft")).to_be_enabled()

        page.locator("#draft").click()
        page.locator("#draft").fill("记得把上次的清单再核对一遍")
        page.locator("#open-directory").click()
        expect(page.locator("#work-title")).to_have_text("全部功能")
        page.locator('[data-feature="skills.enable"]').click()
        expect(page.locator("#directory-detail-title")).to_have_text("文本技能启用")

        if width <= 900:
            page.locator("#open-sessions").click()
        page.get_by_role("navigation", name="工作区").get_by_role("button", name="主会话", exact=True).click()
        expect(page.locator("#draft")).to_have_value("记得把上次的清单再核对一遍")
        expect(page.locator("#draft")).to_be_focused()
        assert not errors
    finally:
        context.close()
