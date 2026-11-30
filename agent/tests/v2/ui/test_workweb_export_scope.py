"""W04.4 导出范围明示的浏览器验收：只导出已载入消息，达到单次返回上限时提示可能截断。

服务端 ``GET …/sessions/{id}/messages`` 单次只返回最近 50 条且没有总量/翻页提示，
导出文件头部与状态行必须写明「仅包含已载入的 N 条消息」；达到 50 条上限时说明
会话可能更长、更早记录暂无法读取。菜单项同步改为「导出已载入消息」。

静态 ``/ui/`` 只演示界面；导出内容用隔离实例 + route 拦截验。
"""

from __future__ import annotations

from playwright.sync_api import expect

from test_workweb_ui import configure_fixture_model, workweb_server  # noqa: F401 - fixtures


def _turns(total):
    """造 total 个回合的服务端消息行（用户+助手各一条）。"""
    rows = []
    for index in range(1, total + 1):
        rows.append({
            "id": f"m-{index}-u", "role": "user",
            "content": f"第 {index} 回合的用户消息",
            "created_at": "2026-12-01T09:00:00+08:00",
        })
        rows.append({
            "id": f"m-{index}-a", "role": "assistant",
            "content": "verified reply",
            "created_at": "2026-12-01T09:00:05+08:00",
        })
    return rows


def _export(page):
    with page.expect_download() as download_info:
        page.locator("#session-list .session-more").first.click()
        page.get_by_role("menuitem", name="导出已载入消息").click()
    return download_info.value.path()


def test_export_states_loaded_scope_and_warns_at_page_cap(ui_browser, workweb_server):
    """50 条（达到单次返回上限）：范围行 + 截断说明都出现。"""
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

        page.route(
            "**/api/v1/agents/*/sessions/*/messages",
            lambda route: route.fulfill(json={"items": _turns(25)}),
        )
        page.locator("#draft").fill("导出范围验收")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-user")).to_have_count(25)

        expect(page.locator("#composer-status")).to_have_text("")
        path = _export(page)
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        assert "导出范围：仅包含已载入的 50 条消息。" in body
        assert "会话可能更长，更早的记录暂无法读取，不在此文件内。" in body
        assert "第 25 回合的用户消息" in body
        expect(page.locator("#composer-status")).to_contain_text(
            "已开始导出：仅含已载入的 50 条消息，会话可能更长，更早记录暂无法读取。"
        )
    finally:
        context.close()


def test_export_of_fully_loaded_history_has_no_truncation_notice(ui_browser, workweb_server):
    """4 条（未达上限）：写明全部载入，不出现截断句，无重复无跨会话。"""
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

        page.route(
            "**/api/v1/agents/*/sessions/*/messages",
            lambda route: route.fulfill(json={"items": _turns(2)}),
        )
        page.locator("#draft").fill("小范围导出验收")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-user")).to_have_count(2)

        path = _export(page)
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        assert "导出范围：仅包含已载入的 4 条消息。" in body
        assert "更早的记录暂无法读取" not in body
        assert body.count("第 1 回合的用户消息") == 1
        assert body.count("第 2 回合的用户消息") == 1
        assert body.count("## 你") == 2 and body.count("## Agent") == 2
        expect(page.locator("#composer-status")).to_contain_text(
            "已开始导出：包含已载入的全部 4 条消息。"
        )
    finally:
        context.close()


def test_export_beyond_page_cap_drops_only_the_oldest_and_says_so(ui_browser, workweb_server):
    """27 回合存 54 条、单次只回最近 50 条：第 1、2 回合确实不在导出内，且文件如此声明。"""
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

        stored = _turns(27)
        page.route(
            "**/api/v1/agents/*/sessions/*/messages",
            lambda route: route.fulfill(json={"items": stored[-50:]}),
        )
        page.locator("#draft").fill("截断行为验收")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-user")).to_have_count(25)

        path = _export(page)
        with open(path, encoding="utf-8") as handle:
            body = handle.read()
        assert body.count("## 你") == 25 and body.count("## Agent") == 25
        assert "第 1 回合的用户消息" not in body, "被服务端上限截掉的最旧回合不应出现"
        assert "第 2 回合的用户消息" not in body
        assert body.count("第 3 回合的用户消息") == 1
        assert body.count("第 27 回合的用户消息") == 1
        assert "导出范围：仅包含已载入的 50 条消息。" in body
    finally:
        context.close()
