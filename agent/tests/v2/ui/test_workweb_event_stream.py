"""W04.5 收尾「实时输出」的浏览器验收：SSE 失效通知驱动刷新，断线续位与鉴权失效。

连接建立后 ``GET /agents/{id}/events/stream``（SSE）持续开启：history 帧只携带
失效通知（count/run_ids），命中当前会话的链路即时刷新、运行摘要随通知刷新；
流自然结束后带 ``Last-Event-ID`` 续位重连；``unauthenticated`` 帧回到连接门。

静态 ``/ui/`` 只演示界面；流生命周期用隔离实例 + route 脚本验。
"""

from __future__ import annotations

import time

from playwright.sync_api import expect

from test_workweb_ui import configure_fixture_model, workweb_server  # noqa: F401 - fixtures

RUN_ID = "11111111-2222-4333-8444-555555555555"


def _sse(frames):
    return "".join(frames).encode("ascii")


def _history_frame(cursor):
    return (
        "id: " + cursor + "\n"
        "event: history\n"
        "data: " + '{"count":1,"run_ids":["' + RUN_ID + '"],"has_more":false,"history_trimmed":false}'
        + "\n\n"
    )


def test_event_stream_frames_refresh_the_conversation_and_resume(ui_browser, workweb_server):
    """history 帧带 Last-Event-ID 续位重连；reset 帧触发会话重读（DOM 可见新内容）。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)

        state = {"mode": "idle", "stream_requests": [], "marker": "刷新前的消息内容"}

        def handle_stream(route):
            state["stream_requests"].append(route.request.headers.get("last-event-id") or "")
            if state["mode"] == "reset":
                route.fulfill(
                    status=200,
                    content_type="text/event-stream",
                    body=_sse(["event: reset\ndata: {\"code\":\"history_cursor_expired\"}\n\n"]),
                )
                return
            if state["mode"] == "unauth":
                route.fulfill(
                    status=200,
                    content_type="text/event-stream",
                    body=_sse(['event: unauthenticated\ndata: {"code":"unauthenticated"}\n\n']),
                )
                return
            index = len(state["stream_requests"])
            route.fulfill(
                status=200,
                content_type="text/event-stream",
                body=_sse([_history_frame("c%d" % index)]),
            )

        def handle_messages(route):
            route.fulfill(json={"items": [{
                "id": "m-marker", "role": "user",
                "content": state["marker"], "created_at": "2026-12-01T09:00:00+08:00",
            }]})

        # 流随连接建立开启：路由必须先于 connect 安装。
        page.route("**/api/v1/agents/*/events/stream*", handle_stream)
        page.route("**/api/v1/agents/*/sessions/*/messages", handle_messages)
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill(token)
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")

        # 建立真实会话（reset 的重读要有对象）。
        page.locator("#draft").fill("事件流刷新验收")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-user")).to_have_count(1)
        expect(page.locator("#thread-log")).to_contain_text("刷新前的消息内容")

        # 流在连接后已开启并随帧结束续位重连（空闲看门狗会自愈卡住的连接）。
        deadline = time.monotonic() + 22
        while time.monotonic() < deadline and len(state["stream_requests"]) < 2:
            time.sleep(0.1)
        assert len(state["stream_requests"]) >= 2, state["stream_requests"]
        assert state["stream_requests"][0] == "", "首次连接不带续位头"
        assert state["stream_requests"][1] == "c1", "重连必须携带上一帧的 Last-Event-ID"

        # reset 帧 → 重读会话：新内容出现在消息流（DOM 级证据）。
        state["marker"] = "重读后的新内容"
        state["mode"] = "reset"
        expect(page.locator("#thread-log")).to_contain_text("重读后的新内容", timeout=20000)

        # unauthenticated 帧 → 回到连接门。
        state["mode"] = "unauth"
        expect(page.locator("#connection-status")).to_have_text("未连接", timeout=15000)
    finally:
        context.close()


def test_event_stream_stops_when_connection_expires(ui_browser, workweb_server):
    """401 断连后事件流随之关闭：不再发起新的 stream 请求。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)

        state = {"stream_requests": 0, "expire": False, "has_pump": None, "tdiag": []}
        page.on("console", lambda msg: state["tdiag"].append(msg.text) if msg.text.startswith("TDIAG") else None)
        served = page.request.get(origin + "/workweb/app.js").text()
        state["has_pump"] = "pumpEventStream" in served
        state["served_markers"] = {
            "abort_any": "AbortSignal.any" in served,
            "expire_log": "TDIAG expire" in served,
        }

        def handle_stream(route):
            state["stream_requests"] += 1
            if state["expire"]:
                route.abort("connectionreset")
                return
            route.fulfill(
                status=200,
                content_type="text/event-stream",
                body=_sse([_history_frame("c%d" % state["stream_requests"])]),
            )

        page.route("**/api/v1/agents/*/events/stream*", handle_stream)
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill(token)
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")

        deadline = time.monotonic() + 40
        while time.monotonic() < deadline and state["stream_requests"] < 2:
            time.sleep(0.1)
        if state["stream_requests"] < 2:
            # 主线程冻结诊断：能响应说明定时器/事件循环活着，不能响应说明有同步长任务。
            try:
                page.evaluate("() => { window.__probe = 0; setTimeout(() => { window.__probe = 1; }, 150); }")
                page.wait_for_function("() => window.__probe === 1", timeout=3000)
                state["page_alive"] = "timers-alive"
            except Exception as exc:
                state["page_alive"] = "timers-frozen: " + str(exc)[:60]
        assert state["stream_requests"] >= 2, ("连接后流必须已开启并重连（含空闲自愈）", state["served_markers"], state.get("page_alive", "n/a"), state["tdiag"][-8:])

        # 触发 401：turns 被拒 → expireConnection → 流停止（确定性，不依赖真实 run）。
        state["expire"] = True

        def expire_everything(route):
            route.fulfill(status=401, json={"error": {"code": "unauthorized", "message": "expired"}})

        page.route("**/api/v1/agents/*/turns", expire_everything)
        page.locator("#draft").fill("触发断连")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#connection-status")).to_have_text("未连接", timeout=15000)

        after = state["stream_requests"]
        time.sleep(1.5)
        assert state["stream_requests"] == after, "断连后不得再发起新的事件流请求"
    finally:
        context.close()
