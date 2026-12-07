"""W04.5 切片二「上下文页」的浏览器验收：四卡计数与 API 对齐，摘要回执读内容或失效原因。

侧栏「上下文」页只读展示：保留历史/窗口估算/回合快照/供应商缓存/持久摘要，
数字逐字来自 GET sessions/{id}/context-overview；摘要正文经
GET runs/{run_id}/context 找到最新摘要引用后读 GET summaries/{summary_id}，
state 非 ready 时显示失效原因（擦除后为 source_erased）。

静态 ``/ui/`` 只演示界面；计数与回执用隔离实例 + route 拦截验。
"""

from __future__ import annotations

from playwright.sync_api import expect
from test_workweb_ui import configure_fixture_model
from test_workweb_ui import workweb_server as workweb_server

OVERVIEW = {
    "session_id": "2608f195-0000-4000-8000-00000000aaaa",
    "title": "上下文页验收",
    "next_seq": 55,
    "message_count": 54,
    "summary": {"revision": 2, "first_seq": 1, "last_seq": 4, "covered_count": 4, "chars": 96},
    "cache": {
        "sample_count": 7,
        "ratio_sample_count": 3,
        "cached_tokens": 900,
        "creation_tokens": 600,
        "hit_percent": 42.9,
    },
    "run_id": "11111111-0000-4000-8000-00000000bbbb",
    "model": None,
    "used_tokens": None,
    "max_tokens": None,
    "history_count": 6,
    "snapshot_count": 2,
    "omitted_count": 1,
    "segments": [],
    "system_prompt": None,
    "stable_prefix": None,
}

RUN_CONTEXT = {
    "snapshots": [
        {"id": "snap-1", "ordinal": 0, "invalidated": False, "summaries": []},
        {
            "id": "snap-2",
            "ordinal": 1,
            "invalidated": False,
            "summaries": [
                {
                    "id": "22222222-0000-4000-8000-00000000cccc",
                    "revision": 2,
                    "state": "ready",
                    "covered_count": 4,
                    "first_seq": 1,
                    "last_seq": 4,
                },
            ],
        },
    ],
    "attempts": [],
}

SUMMARY_READY = {
    "id": "22222222-0000-4000-8000-00000000cccc",
    "state": "ready",
    "revision": 2,
    "covered_count": 4,
    "content": "这是持久摘要正文。",
}

SUMMARY_ERASED = {
    "id": "22222222-0000-4000-8000-00000000cccc",
    "state": "invalidated",
    "error_code": "source_erased",
    "revision": 2,
    "covered_count": 4,
    "content": "",
}


def _connect(page, origin, token):
    page.goto(f"{origin}/workweb/")
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#owner-token").fill(token)
    page.locator("#connect").click()
    expect(page.locator("#connection-status")).to_have_text("已连接实例")


def _open_context(page):
    page.get_by_role("navigation", name="工作区").get_by_role("button", name="会话上下文").click()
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
            base + "/sessions/" + sessions[0]["id"] + "/context-overview", headers=headers
        ).json()

        _open_context(page)
        expect(page.locator("#work-list")).to_contain_text("摘要策略")
        live_output = page.locator("#work-list .context-live-output")
        live_output.get_by_role("button", name="查看当前输出").click()
        expect(live_output).to_contain_text("当前没有可读取的临时输出。")
        items = page.locator("#work-list > li:not(.context-summary)")
        expect(items.filter(has_text="保留历史")).to_contain_text(
            "共 %d 条消息（序列到 %d）" % (overview["message_count"], overview["next_seq"])
        )
        window_item = items.filter(has_text="窗口估算")
        if overview["used_tokens"] is not None:
            expect(window_item).to_contain_text(
                "最近运行约 %s tokens；模型声明上限 %s tokens。" % (overview["used_tokens"], overview["max_tokens"])
            )
        else:
            expect(window_item).to_contain_text("尚未登记")
        expect(items.filter(has_text="回合快照")).to_contain_text("%d 个快照" % overview["snapshot_count"])
        cache_item = items.filter(has_text="供应商缓存")
        if overview["cache"]["sample_count"]:
            expect(cache_item).to_contain_text("最近 %d 次主调用样本" % overview["cache"]["sample_count"])
        else:
            expect(cache_item).to_contain_text("还没有已上报的主调用样本")
        summary_item = items.filter(has_text="持久摘要")
        if overview["summary"]:
            expect(summary_item).to_contain_text(
                "覆盖 %d–%d（%d 条 · %d 字）· 修订 %d。"
                % (
                    overview["summary"]["first_seq"],
                    overview["summary"]["last_seq"],
                    overview["summary"]["covered_count"],
                    overview["summary"]["chars"],
                    overview["summary"]["revision"],
                )
            )
        else:
            expect(summary_item).to_contain_text("暂无就绪摘要")

        page.get_by_role("navigation", name="工作区").get_by_role("button", name="工作进展").click()
        card = page.locator("#work-board .board-card").first
        card.locator(".board-toggle").click()
        details = card.locator("details", has_text="查看配置与技能快照")
        run_path = f"/runs/{overview['run_id']}"
        with (
            page.expect_response(lambda item: item.url.endswith(run_path + "/configuration")) as config,
            page.expect_response(lambda item: item.url.endswith(run_path + "/skills")) as skills,
        ):
            details.locator("summary").click()
        assert config.value.ok, config.value.text()
        assert skills.value.ok, skills.value.text()
        captured = config.value.json()
        expect(details).to_contain_text(captured["model"])
        expect(details).to_contain_text(f"输出上限 {captured['output_tokens']} tokens")
        expected = "本轮快照没有技能条目。" if skills.value.json()["captured"] else "本轮未登记技能快照。"
        expect(details).to_contain_text(expected)
        # W20.1：同一详情展示本次运行实际提供给模型的工具清单，名称与路由报告逐项一致。
        report = page.request.get(f"{base}/runs/{overview['run_id']}/routing", headers=headers).json()
        expect(details).to_contain_text("本轮工具")
        assert report["calls"], report
        first = report["calls"][0]
        expect(details).to_contain_text("第 %d 次调用" % first["ordinal"])
        names = list(dict.fromkeys(tool["name"] for call in report["calls"] for tool in call["tools"]))
        assert names, report
        for name in names[:5]:
            expect(details).to_contain_text(name)
    finally:
        context.close()


def test_run_snapshot_tools_never_reuse_the_previous_run(ui_browser, workweb_server):
    """W20.1 负向：没有工具快照的运行如实显示，展开另一条运行不会沿用上一条的工具名。"""
    origin, _ = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        base = "/api/v1/agents/local-agent"
        runs = [
            {
                "id": "run-tools",
                "session_id": "main",
                "state": "succeeded",
                "title": "带工具的运行",
                "created_at": "2026-12-07T10:00:00+08:00",
            },
            {
                "id": "run-old",
                "session_id": "main",
                "state": "succeeded",
                "title": "旧运行",
                "created_at": "2026-12-07T09:00:00+08:00",
            },
            {
                "id": "run-more",
                "session_id": "main",
                "state": "succeeded",
                "title": "长运行",
                "created_at": "2026-12-07T08:00:00+08:00",
            },
        ]
        responses = {
            "/api/v1/version": {"api_version": 1},
            "/api/v1/agents": {"items": [{"id": "local-agent", "name": "小鱼"}]},
            f"{base}/sessions": {"items": [{"id": "main", "title": "快照会话"}]},
            f"{base}/omniweave/main-session": {"session_id": "main", "enabled": False},
            f"{base}/sessions/main/messages": {"items": []},
            f"{base}/sessions/main/todos": {"todos": []},
            f"{base}/approvals": {"items": []},
            f"{base}/runs": {"items": runs},
            f"{base}/runs/run-tools/configuration": {"model": "mock-model", "output_tokens": 100},
            f"{base}/runs/run-tools/skills": {"captured": True, "items": []},
            f"{base}/runs/run-tools/routing": {
                "calls": [
                    {"ordinal": 1, "tools": [{"name": "files_read"}, {"name": "files_write"}]},
                    {"ordinal": 2, "tools": [{"name": "files_read"}]},
                ],
                "has_more": False,
                "route": {"recorded": True},
            },
            f"{base}/runs/run-old/configuration": {"model": "mock-model", "output_tokens": 100},
            f"{base}/runs/run-old/skills": {"captured": True, "items": []},
            f"{base}/runs/run-old/routing": {"calls": [], "has_more": False, "route": {"recorded": False}},
            f"{base}/runs/run-more/configuration": {"model": "mock-model", "output_tokens": 100},
            f"{base}/runs/run-more/skills": {"captured": True, "items": []},
            f"{base}/runs/run-more/routing": {
                "calls": [{"ordinal": 1, "tools": [{"name": "files_read"}]}],
                "has_more": True,
                "unrecorded_turn_calls": 3,
                "route": {"recorded": True},
            },
        }

        def respond(route):
            path = route.request.url.removeprefix(origin).split("?", 1)[0]
            route.fulfill(status=200 if path in responses else 404, json=responses.get(path, {}))

        page.route("**/api/v1/**", respond)
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill("local-fixture-token")
        page.locator("#connect").click()
        page.get_by_role("navigation", name="工作区").get_by_role("button", name="工作进展").click()
        expect(page.locator("#work-title")).to_have_text("工作进展")
        rows = page.locator("#work-board .board-card")

        tools_card = rows.filter(has_text="带工具的运行")
        tools_card.locator(".board-toggle").click()
        tools_run = tools_card.locator("details", has_text="查看配置与技能快照")
        tools_run.locator("summary").click()
        expect(tools_run).to_contain_text("本轮工具")
        expect(tools_run).to_contain_text("第 1 次调用")
        expect(tools_run).to_contain_text("files_read、files_write")
        expect(tools_run).to_contain_text("第 2 次调用")

        old_card = rows.filter(has_text="旧运行")
        old_card.locator(".board-toggle").click()
        old_run = old_card.locator("details", has_text="查看配置与技能快照")
        old_run.locator("summary").click()
        expect(old_run).to_contain_text("没有登记工具快照")
        expect(old_run).not_to_contain_text("files_write")

        more_card = rows.filter(has_text="长运行")
        more_card.locator(".board-toggle").click()
        more_run = more_card.locator("details", has_text="查看配置与技能快照")
        more_run.locator("summary").click()
        expect(more_run).to_contain_text("只列出前 64 次调用")
        expect(more_run).to_contain_text("另有 3 次回合调用未被报告登记")

        page.get_by_role("navigation", name="工作区").get_by_role("button", name="主会话").click()
        page.get_by_role("navigation", name="工作区").get_by_role("button", name="工作进展").click()
        again_card = page.locator("#work-board .board-card").filter(has_text="旧运行")
        again_card.locator(".board-toggle").click()
        again = again_card.locator("details", has_text="查看配置与技能快照")
        again.locator("summary").click()
        expect(again).to_contain_text("没有登记工具快照")
        expect(again).not_to_contain_text("files_read")

        # W20.2：本轮工具名可打开已有公开字段的会话预填表单；草稿由用户显式发送。
        reopened_card = page.locator("#work-board .board-card").filter(has_text="带工具的运行")
        reopened_card.locator(".board-toggle").click()
        reopened = reopened_card.locator("details", has_text="查看配置与技能快照")
        reopened.locator("summary").click()
        reopened.get_by_role("button", name="files_read", exact=True).first.click()
        expect(page.locator("#work-title")).to_have_text("全部功能")
        expect(page.locator("#directory-detail-title")).to_have_text("读取工作区文件")
        expect(page.locator("#directory-detail-body")).to_contain_text("工作区文件路径")
        page.locator("#directory-detail-body .compose-input").fill("notes/2026/todo.md")
        page.get_by_role("button", name="在主会话发起", exact=True).click()
        expect(page.locator("#draft")).to_have_value(
            "请读取工作区文件 notes/2026/todo.md，汇报内容要点并确认实际路径。"
        )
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
            "最近 7 次主调用样本，命中 42.9%；复用 900 tokens，新建 600 tokens。"
        )
        expect(items.filter(has_text="持久摘要")).to_contain_text("覆盖 1–4（4 条 · 96 字）· 修订 2。")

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


def test_default_entry_walks_run_tools_and_directory_history(ui_browser, workweb_server):
    """W21/W22 收口：从默认入口先查发送前可用工具并预填草稿，发送后读历史工具快照。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        agents = configure_fixture_model(page, origin, token)
        headers = {"Authorization": f"Bearer {token}"}
        page.goto(origin)
        expect(page).to_have_url(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")

        # W22：尚未发送首条消息的新会话也能先查可用工具；预填只写草稿。
        page.locator("#dock-tools").click()
        dialog = page.locator("#runtime-tools-dialog")
        expect(dialog).to_be_visible()
        expect(page.locator("#runtime-tools-scope")).to_contain_text("新会话")
        expect(page.locator("#runtime-tools-scope")).to_contain_text("共 ")
        rows = page.locator("#runtime-tools-list .runtime-tools-row")
        expect(rows.filter(has_text="files_read")).to_have_count(1)
        page.locator("#runtime-tools-search").fill("files_read")
        expect(rows.filter(has_text="files_read")).to_have_count(1)
        expect(rows.filter(has_text="files_write")).to_have_count(0)
        rows.filter(has_text="files_read").get_by_role("button", name="打开预填表单").click()
        expect(dialog).to_be_hidden()
        expect(page.locator("#directory-detail-title")).to_have_text("读取工作区文件")
        page.locator("#directory-detail-body .compose-input").fill("notes/2026/todo.md")
        page.get_by_role("button", name="在主会话发起", exact=True).click()
        expect(page.locator("#draft")).to_have_value(
            "请读取工作区文件 notes/2026/todo.md，汇报内容要点并确认实际路径。"
        )
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant:not(.message-live)")).to_have_count(1)

        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        sessions = page.request.get(base + "/sessions", headers=headers).json()["items"]
        session = sessions[0]["id"]
        messages = page.request.get(base + "/sessions/" + session + "/messages", headers=headers).json()["items"]
        run_id = next(row["run_id"] for row in messages if row.get("run_id"))
        report = page.request.get(base + "/runs/" + run_id + "/routing", headers=headers).json()
        assert report["calls"], report

        page.get_by_role("navigation", name="工作区").get_by_role("button", name="工作进展").click()
        card = page.locator("#work-board .board-card").first
        card.locator(".board-toggle").click()
        details = card.locator("details", has_text="查看配置与技能快照")
        details.locator("summary").click()
        expect(details).to_contain_text("本轮工具")
        names = [tool["name"] for call in report["calls"] for tool in call["tools"]]
        for name in list(dict.fromkeys(names))[:5]:
            expect(details).to_contain_text(name)

        page.locator("#open-directory").click()
        expect(page.locator("#work-title")).to_have_text("全部功能")
        page.locator("#directory-search").fill("发送前工具")
        expect(page.locator('#directory-groups [data-feature="runtime_tools"]')).to_be_visible()
        page.locator('[data-feature="runtime_tools"]').click()
        expect(page.locator("#directory-detail-title")).to_have_text("动态工具与回合专属工具")
        detail = page.locator("#directory-detail-body")
        expect(detail).to_contain_text("发送前查询可用工具、公开参数与插件快照")
        page.locator(".directory-destination button").click()
        expect(dialog).to_be_visible()
        expect(page.locator("#runtime-tools-scope")).to_contain_text("当前会话")
        page.get_by_role("button", name="关闭", exact=True).last.click()
        expect(dialog).to_be_hidden()

        page.get_by_role("navigation", name="工作区").get_by_role("button", name="主会话").click()
        expect(page.locator("#thread-log .message-user")).to_contain_text("请读取工作区文件")
        expect(page.locator("#thread-log .message-user")).not_to_contain_text("日常收口")
        assert not errors, errors
    finally:
        context.close()
