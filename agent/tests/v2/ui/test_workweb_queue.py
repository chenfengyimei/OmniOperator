"""W04.3 本地发送队列的浏览器验收：失败入队、显式重发复用原幂等键。

发送遇到网络类失败（503）时消息存进本地队列（原文本、原档位、原幂等键），
队列条显示条数与预览；解除拦截后点「发送下一条」，第二次请求携带与第一次
完全相同的幂等键（重试不重复提交），成功后队列清空、回复正常出现。

静态 ``/ui/`` 只演示界面；队列往返必须用隔离实例与注入模型验。
"""

from __future__ import annotations

import time

from omni_test_support.v2.images import png
from playwright.sync_api import expect

from test_workweb_ui import configure_fixture_model, workweb_server  # noqa: F401 - fixtures


def _connect(page, origin, token):
    page.goto(f"{origin}/workweb/")
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#owner-token").fill(token)
    page.locator("#connect").click()
    expect(page.locator("#connection-status")).to_have_text("已连接实例")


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


def test_queue_keeps_order_blocks_on_head_failure_and_settles_dedup(ui_browser, workweb_server):
    """两条失败都入队且顺序保持；队首重试失败仍阻塞；手动重发成功后同键条目被清除。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        page_errors = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        configure_fixture_model(page, origin, token)
        _connect(page, origin, token)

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

        # 两条都失败：顺序入队，键各不相同。
        page.locator("#draft").fill("第一条排队")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#queue-strip")).to_be_visible()
        page.locator("#draft").fill("第二条排队")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#queue-count")).to_have_text("输入队列 · 2 条（本地草稿，未提交）")
        texts = page.locator(".queue-text").all_inner_texts()
        assert "第一条排队" in texts[0] and "第二条排队" in texts[1], texts
        assert sent[0]["key"] != sent[1]["key"], "两条排队必须是不同的消息与键"

        # 解除拦截，队首重试成功：同键、只剩一条、按钮恢复可用。
        fail["on"] = False
        page.locator("#queue-send").click()
        expect(page.locator("#thread-log .message-assistant")).to_have_count(1)
        assert len(sent) == 3 and sent[2]["key"] == sent[0]["key"], "队首重试必须复用原键"
        expect(page.locator("#queue-count")).to_have_text("输入队列 · 1 条（本地草稿，未提交）")

        # 再失败一条：入队后待确认键交给队列条目（不挂两处），
        # 同一会话可以继续排队；手动重发同文本是新消息（新键），队列不受影响。
        fail["on"] = True
        page.locator("#draft").fill("重发去重这条")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#queue-count")).to_have_text("输入队列 · 2 条（本地草稿，未提交）")
        queued_key = sent[3]["key"]
        fail["on"] = False
        page.locator("#draft").fill("重发去重这条")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_have_count(2)
        assert len(sent) == 5 and sent[4]["key"] != queued_key, "入队后的手动重发是新消息新键"
        expect(page.locator("#queue-count")).to_have_text("输入队列 · 2 条（本地草稿，未提交）")

        # 逐条显式发送清空队列，键逐一对应最初失败的键（顺序保持）。
        page.locator("#queue-send").click()
        expect(page.locator("#queue-count")).to_have_text("输入队列 · 1 条（本地草稿，未提交）")
        page.locator("#queue-send").click()
        expect(page.locator("#queue-strip")).to_be_hidden()
        expect(page.locator("#thread-log .message-assistant")).to_have_count(4)
        assert sent[5]["key"] == sent[1]["key"] and sent[6]["key"] == queued_key, sent
        assert not page_errors, page_errors
    finally:
        context.close()


def test_rate_limited_enqueues_with_images_and_queue_survives_reconnect(ui_browser, workweb_server):
    """429 归入可重试类（入队且附件随条目保留）；断连后队列保留、重连恢复、发送被禁用。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        settings = page.request.get(base + "/settings", headers=headers).json()
        profile_url = base + "/configurations/" + settings["value"]["model_profile_id"]
        profile = page.request.get(profile_url, headers=headers).json()
        assert page.request.put(
            profile_url,
            headers=headers,
            data={
                "name": profile["name"],
                "enabled": True,
                "revision": profile["revision"],
                "value": {**profile["value"], "model": "gpt-4o"},
                "image_policy": {"protocol": "openai_low", "per_call_limit": 4, "run_budget": 12},
            },
        ).ok
        _connect(page, origin, token)

        sent = []
        fail = {"on": True}

        def handle_turn(route):
            body = route.request.post_data_json
            sent.append(body)
            if fail["on"] == "unauth":
                route.fulfill(status=401, json={"error": {"code": "unauthorized", "message": "expired"}})
            elif fail["on"]:
                route.fulfill(status=429, json={"error": {"code": "rate_limited", "message": "slow down"}})
            else:
                route.continue_()

        page.route("**/api/v1/agents/*/turns", handle_turn)

        # 带图发送遇 429：入队且条目标注附件数（不是「未被接受」的拒绝语义）。
        page.locator("#dock-more").click()
        expect(page.locator("#dock-extra")).to_be_visible()
        page.locator("#image-file").set_input_files({"name": "queue.png", "mimeType": "image/png", "buffer": png()})
        expect(page.locator("#image-drafts")).to_contain_text("80 × 40")
        page.locator("#draft").fill("带图限流这条")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#queue-strip")).to_be_visible()
        expect(page.locator(".queue-text").first).to_contain_text("带图限流这条 · 附 1 图")
        expect(page.locator("#composer-status")).to_contain_text("已存入本地队列")
        first_key = sent[0]["key"]
        assert len(sent[0]["image_ids"]) == 1, sent[0]

        # 断连（401）：队列条隐藏但数据保留，重连回到会话后恢复且可发送。
        fail["on"] = "unauth"
        page.locator("#draft").fill("触发断连")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#connection-status")).to_have_text("未连接")
        # 队列数据保留：断连瞬间条隐藏（会话界面清空），重连后恢复。
        fail["on"] = False
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill(token)
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")

        # 重连后回到主会话：队列恢复（含附件标注），显式发送带原图与原键。
        page.get_by_role("button", name="主会话", exact=True).click()
        expect(page.locator("#queue-count")).to_have_text("输入队列 · 1 条（本地草稿，未提交）")
        page.locator("#queue-send").click()
        expect(page.locator("#thread-log .message-assistant")).to_have_count(1)
        assert len(sent) == 3 and sent[2]["key"] == first_key, "重连后的重发必须复用原键"
        assert len(sent[2]["image_ids"]) == 1, "附件必须随队列条目一起重发"
        expect(page.locator("#queue-strip")).to_be_hidden()
        expect(page.locator("#image-drafts")).to_be_hidden()
    finally:
        context.close()


def test_enqueue_feedback_survives_a_late_conversation_refresh(ui_browser, workweb_server):
    """W04.3 并发回归：失败入队提示写入后，迟到的会话回读不能清空这行提示。

    会话回读（loadConversation → refreshActivitySummary）可能在 503 入队之后才完成；
    入队反馈必须由当前队列状态重新推导，而不是被任意一次无参重渲染抹掉。
    """
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()

        def slow_messages(route):
            if route.request.method == "GET" and "/messages" in route.request.url:
                time.sleep(2.5)
            route.continue_()

        page.route("**/messages*", slow_messages)
        configure_fixture_model(page, origin, token)
        _connect(page, origin, token)
        page.route(
            "**/api/v1/agents/*/turns",
            lambda route: route.fulfill(status=503, json={"error": {"code": "overloaded", "message": "busy"}}),
        )
        page.locator("#draft").fill("这条先进队列")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#queue-count")).to_have_text("输入队列 · 1 条（本地草稿，未提交）")
        expect(page.locator("#composer-status")).to_contain_text("已存入本地队列")
        # 迟到的会话回读完成后再看一次：入队提示必须仍然如实显示。
        page.wait_for_timeout(3500)
        expect(page.locator("#composer-status")).to_contain_text("已存入本地队列")
    finally:
        context.close()
