"""W04.5 切片二「上下文页」的浏览器验收：四卡计数与 API 对齐，摘要回执读内容或失效原因。

侧栏「上下文」页只读展示：保留历史/窗口估算/回合快照/供应商缓存/持久摘要，
数字逐字来自 GET sessions/{id}/context-overview；摘要正文经
GET runs/{run_id}/context 找到最新摘要引用后读 GET summaries/{summary_id}，
state 非 ready 时显示失效原因（擦除后为 source_erased）。

静态 ``/ui/`` 只演示界面；计数与回执用隔离实例 + route 拦截验。
"""

from __future__ import annotations

from playwright.sync_api import expect

from test_workweb_ui import configure_fixture_model, workweb_server  # noqa: F401 - fixtures

OVERVIEW = {
    "session_id": "2608f195-0000-4000-8000-00000000aaaa",
    "title": "上下文页验收",
    "next_seq": 55,
    "message_count": 54,
    "summary": {"revision": 2, "first_seq": 1, "last_seq": 4, "covered_count": 4, "chars": 96},
    "cache": {
        "sample_count": 7, "ratio_sample_count": 3,
        "cached_tokens": 900, "creation_tokens": 600, "hit_percent": 42.9,
    },
    "run_id": "11111111-0000-4000-8000-00000000bbbb",
    "model": None, "used_tokens": None, "max_tokens": None,
    "history_count": 6, "snapshot_count": 2, "omitted_count": 1,
    "segments": [], "system_prompt": None, "stable_prefix": None,
}

RUN_CONTEXT = {
    "snapshots": [
        {"id": "snap-1", "ordinal": 0, "invalidated": False, "summaries": []},
        {"id": "snap-2", "ordinal": 1, "invalidated": False, "summaries": [
            {"id": "22222222-0000-4000-8000-00000000cccc", "revision": 2, "state": "ready",
             "covered_count": 4, "first_seq": 1, "last_seq": 4},
        ]},
    ],
    "attempts": [],
}

SUMMARY_READY = {
    "id": "22222222-0000-4000-8000-00000000cccc", "state": "ready", "revision": 2,
    "covered_count": 4, "content": "这是持久摘要正文。",
}

SUMMARY_ERASED = {
    "id": "22222222-0000-4000-8000-00000000cccc", "state": "invalidated",
    "error_code": "source_erased", "revision": 2, "covered_count": 4, "content": "",
}


def _connect(page, origin, token):
    page.goto(f"{origin}/workweb/")
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#owner-token").fill(token)
    page.locator("#connect").click()
    expect(page.locator("#connection-status")).to_have_text("已连接实例")


def _open_context(page):
    page.get_by_role("navigation", name="工作区").get_by_role(
        "button", name="会话上下文").click()
    expect(page.locator("#work-title")).to_have_text("会话上下文")


def test_context_page_counters_come_from_the_api(ui_browser, workweb_server):
    """真实概览：一条回合后消息计数/窗口/快照/缓存与 API 逐字对齐。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        headers = {"Authorization": f"Bearer {token}"}
        _connect(page, origin, token)
        page.locator("#draft").fill("上下文页计数验收")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant:not(.message-live)")).to_have_count(1)

        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        sessions = page.request.get(base + "/sessions", headers=headers).json()["items"]
        overview = page.request.get(
            base + "/sessions/" + sessions[0]["id"] + "/context-overview", headers=headers).json()

        _open_context(page)
        items = page.locator("#work-list > li:not(.context-summary)")
        expect(items.filter(has_text="保留历史")).to_contain_text(
            "共 %d 条消息（序列到 %d）" % (overview["message_count"], overview["next_seq"]))
        window_item = items.filter(has_text="窗口估算")
        if overview["used_tokens"] is not None:
            expect(window_item).to_contain_text(
                "最近运行约 %s tokens；模型声明上限 %s tokens。"
                % (overview["used_tokens"], overview["max_tokens"]))
        else:
            expect(window_item).to_contain_text("尚未登记")
        expect(items.filter(has_text="回合快照")).to_contain_text(
            "%d 个快照" % overview["snapshot_count"])
        cache_item = items.filter(has_text="供应商缓存")
        if overview["cache"]["sample_count"]:
            expect(cache_item).to_contain_text(
                "最近 %d 次主调用样本" % overview["cache"]["sample_count"])
        else:
            expect(cache_item).to_contain_text("还没有已上报的主调用样本")
        summary_item = items.filter(has_text="持久摘要")
        if overview["summary"]:
            expect(summary_item).to_contain_text(
                "覆盖 %d–%d（%d 条 · %d 字）· 修订 %d。"
                % (overview["summary"]["first_seq"], overview["summary"]["last_seq"],
                   overview["summary"]["covered_count"], overview["summary"]["chars"],
                   overview["summary"]["revision"]))
        else:
            expect(summary_item).to_contain_text("暂无就绪摘要")
    finally:
        context.close()


def test_context_page_shows_summary_receipt_ready_and_erased(ui_browser, workweb_server):
    """拦截三段合同：概览计数逐字对齐；摘要回执 ready 显正文、擦除后显失效原因。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        _connect(page, origin, token)
        # 只等用户消息入库（建立会话即可）：回执链路全部走 route 拦截，不依赖真实 run 完成。
        page.locator("#draft").fill("摘要回执验收")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-user")).to_have_count(1)

        summary_state = {"row": SUMMARY_READY}
        page.route("**/context-overview", lambda route: route.fulfill(json=OVERVIEW))
        page.route("**/runs/*/context", lambda route: route.fulfill(json=RUN_CONTEXT))
        page.route("**/summaries/*", lambda route: route.fulfill(json=summary_state["row"]))

        _open_context(page)
        items = page.locator("#work-list > li:not(.context-summary)")
        expect(items.filter(has_text="保留历史")).to_contain_text("6 条进入上下文；共 54 条消息（序列到 55）")
        expect(items.filter(has_text="窗口估算")).to_contain_text("尚未登记；下一次运行结束后由实例上报。")
        expect(items.filter(has_text="回合快照")).to_contain_text("2 个快照；登记时省略 1 条。")
        expect(items.filter(has_text="供应商缓存")).to_contain_text(
            "最近 7 次主调用样本，命中 42.9%；复用 900 tokens，新建 600 tokens。")
        expect(items.filter(has_text="持久摘要")).to_contain_text(
            "覆盖 1–4（4 条 · 96 字）· 修订 2。")

        receipt = page.locator("#work-list .context-summary")
        expect(receipt).to_contain_text("摘要正文 · 修订 2 · 已覆盖 4 条消息")
        expect(receipt).to_contain_text("这是持久摘要正文。")

        # 擦除来源后：摘要失效，回执显示状态与原因。
        summary_state["row"] = SUMMARY_ERASED
        _open_context(page)
        receipt = page.locator("#work-list .context-summary")
        expect(receipt).to_contain_text("摘要已失效或未完成")
        expect(receipt).to_contain_text("状态 invalidated · source_erased")
        expect(receipt).to_contain_text("摘要会在新回合重建")
    finally:
        context.close()
