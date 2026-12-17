"""WorkWeb serves an isolated real API and keeps deliverables in the right pane."""

from __future__ import annotations

import asyncio
import datetime as dt
import functools
import http.server
import json
import socket
import sqlite3
import threading
import time
import uuid
from contextlib import closing, contextmanager

import pytest
import uvicorn
from omni_test_support.paths import REPOSITORY_ROOT
from omni_test_support.v2.http import LocalModel
from playwright.sync_api import expect

from omni.composition.http import http_app
from omni.domain.contracts import BusinessError, Invocation, ModelReply

USER_MEMORY_TEXT = "请记住：我周三下午有空。以后安排事情避开那个时间。"
MEMORY_QUOTE = "我周三下午有空"
MEMORY_REPLY = "已经记下了，周三下午会避开。"


class MemoryApprovalModel:
    """Ask to save one memory; the second turn call answers after the decision."""

    async def complete(self, messages, tools, settings):
        names = {tool.name for tool in tools}
        if "memory_remember" not in names:
            return ModelReply("好的。", cost_micro=0)
        if not any(message["role"] == "tool" for message in messages):
            return ModelReply(
                "",
                (
                    Invocation(
                        "memory-approval",
                        "memory_remember",
                        {"content": "用户周三下午有空", "quote": MEMORY_QUOTE},
                    ),
                ),
                cost_micro=0,
            )
        if "denied" in str(messages[-1].get("content", "")).lower():
            return ModelReply("好的，不记了。", cost_micro=0)
        return ModelReply(MEMORY_REPLY, cost_micro=0)


class DelegatingModel:
    """Delegate one focused goal to a real child run, then report the parent result."""

    async def complete(self, messages, tools, settings):
        names = {tool.name for tool in tools}
        child = any(
            message["role"] == "user" and str(message["content"]).startswith("Delegated task.") for message in messages
        )
        if child:
            return ModelReply("Child summary: notes classified.", cost_micro=0)
        if "delegate_task" in names and not any(message["role"] == "tool" for message in messages):
            return ModelReply(
                "",
                (Invocation("delegate", "delegate_task", {"goal": "classify the notes"}),),
                cost_micro=0,
            )
        return ModelReply("Parent completed.", cost_micro=0)


CLARIFY_QUESTIONS = [{"question": "Which approach should I take?", "choices": ["Alpha", "Beta"]}]


class ClarifyingModel:
    """Ask one structured question, then report which answer reached the model."""

    async def complete(self, messages, tools, settings):
        if "clarify" not in {tool.name for tool in tools}:
            return ModelReply("好的。", cost_micro=0)
        if not any(message["role"] == "tool" for message in messages):
            return ModelReply(
                "",
                (Invocation("clarify", "clarify", {"questions": CLARIFY_QUESTIONS}),),
                cost_micro=0,
                completion_reason="tool_calls",
            )
        text = str(messages[-1].get("content", ""))
        if "cancelled" in text.lower():
            return ModelReply("这次先不选。", cost_micro=0)
        if "Alpha" in text:
            return ModelReply("按 Alpha 继续。", cost_micro=0)
        return ModelReply("按 Beta 继续。", cost_micro=0)


class TodoModel:
    """Read the task plan, write one observed item, then answer."""

    async def complete(self, messages, tools, settings):
        if "todo_list" not in {tool.name for tool in tools}:
            return ModelReply("好的。", cost_micro=0)
        results = [message for message in messages if message["role"] == "tool"]
        if not results:
            return ModelReply(
                "",
                (Invocation("todo-read", "todo_list", {}),),
                cost_micro=0,
                completion_reason="tool_calls",
            )
        if len(results) == 1:
            return ModelReply(
                "",
                (
                    Invocation(
                        "todo-write",
                        "todo_list",
                        {
                            "revision": 0,
                            "todos": [{"id": "t1", "content": "核对会议时间", "status": "pending"}],
                        },
                    ),
                ),
                cost_micro=0,
                completion_reason="tool_calls",
            )
        return ModelReply("任务已经列好了。", cost_micro=0)


class TwoSessionClarifyModel:
    """Ask a session-specific question; both sessions stay pending for the UI scope test."""

    async def complete(self, messages, tools, settings):
        if "clarify" not in {tool.name for tool in tools}:
            return ModelReply("好的。", cost_micro=0)
        last_user = max((i for i, message in enumerate(messages) if message["role"] == "user"), default=0)
        if not any(message["role"] == "tool" for message in messages[last_user:]):
            text = str(messages[last_user].get("content", ""))
            question = "选择 A 后怎么继续？" if "A" in text else "选择 B 后怎么继续？"
            return ModelReply(
                "",
                (
                    Invocation(
                        "clarify", "clarify", {"questions": [{"question": question, "choices": ["继续", "停止"]}]}
                    ),
                ),
                cost_micro=0,
                completion_reason="tool_calls",
            )
        return ModelReply("已经收到你的选择。", cost_micro=0)


def _worker_payload(messages):
    text = str(next(message["content"] for message in reversed(messages) if message["role"] == "user"))
    if text.startswith("OmniWeave Worker."):
        return json.loads(text.split("\n", 1)[1])
    return {}


def _worker_goal(messages):
    return _worker_payload(messages).get("goal")


class DispatchArtifactModel:
    """Plan two tasks; one publishes an artifact, the other verifies the report."""

    async def complete(self, messages, tools, settings):
        goal = _worker_goal(messages)
        if goal == "write report":
            results = [message for message in messages if message["role"] == "tool"]
            if not results:
                payload = _worker_payload(messages)
                key = payload.get("task_key")
                readers = payload.get("artifact_readers")
                if not key or not readers:
                    return ModelReply("Worker prompt is missing artifact task metadata", cost_micro=0)
                return ModelReply(
                    "Publish",
                    (
                        Invocation(
                            "publish",
                            "publish_artifact",
                            {
                                "name": key,
                                "key": key,
                                "expected_version": 0,
                                "readers": readers,
                                "text": "交付正文：明天的安排已经整理好。",
                            },
                        ),
                    ),
                    cost_micro=0,
                    completion_reason="tool_calls",
                )
            return ModelReply("报告已发布。", cost_micro=0)
        if goal == "update report":
            return ModelReply("已更新报告。", cost_micro=0)
        if goal:
            return ModelReply("已核对报告。", cost_micro=0)
        if "owa_plan" in {tool.name for tool in tools}:
            if any(message["role"] == "tool" for message in messages):
                return ModelReply("已安排。", cost_micro=0)
            text = str(next(message["content"] for message in reversed(messages) if message["role"] == "user"))
            update = "更新" in text
            return ModelReply(
                "Plan",
                (
                    Invocation(
                        "plan",
                        "owa_plan",
                        {
                            "tasks": [
                                {
                                    "key": "report",
                                    "goal": "update report" if update else "write report",
                                    "profile": "documentation",
                                    "artifact_readers": ["check"],
                                    "max_calls": 8,
                                },
                                {
                                    "key": "check",
                                    "goal": "review report",
                                    "profile": "verification",
                                    "depends_on": ["report"],
                                    "max_calls": 8,
                                },
                            ]
                        },
                    ),
                ),
                cost_micro=0,
                completion_reason="tool_calls",
            )
        return ModelReply("好的。", cost_micro=0)


class DispatchSecondArtifactModel(DispatchArtifactModel):
    """Publish a second report artifact when the goal is revised."""

    async def complete(self, messages, tools, settings):
        if _worker_goal(messages) == "update report":
            results = [message for message in messages if message["role"] == "tool"]
            if not results:
                payload = _worker_payload(messages)
                key = payload.get("task_key")
                readers = payload.get("artifact_readers")
                prior = payload.get("prior_artifacts") or []
                if not key or not readers:
                    return ModelReply("Worker prompt is missing artifact task metadata", cost_micro=0)
                if not any(item.get("name") == "report" and item.get("version") == 1 for item in prior):
                    return ModelReply("Worker prompt is missing the prior artifact", cost_micro=0)
                return ModelReply(
                    "Publish v2",
                    (
                        Invocation(
                            "publish-v2",
                            "publish_artifact",
                            {
                                "name": key,
                                "key": key,
                                "expected_version": 0,
                                "readers": readers,
                                "text": "第二版正文（基于第 1 版）：会议改到下午，资料已经归档。",
                            },
                        ),
                    ),
                    cost_micro=0,
                    completion_reason="tool_calls",
                )
            return ModelReply("第二版已发布。", cost_micro=0)
        return await super().complete(messages, tools, settings)


class SlowModel:
    """Keep the run alive long enough for the view to stop it."""

    async def complete(self, messages, tools, settings):
        await asyncio.sleep(10)
        return ModelReply("慢慢答完了。", cost_micro=0)


class _QuietStaticHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002 - signature from stdlib
        pass

    def translate_path(self, path):
        # WorkWeb 的主题色板真源在 web/ui/tokens.css；预览目录里没有 /assets。
        # 只映射这一个文件，让静态预览与实例入口读到同一份色板。
        clean = path.split("?", 1)[0].split("#", 1)[0]
        if clean == "/assets/ui/tokens.css":
            return str(REPOSITORY_ROOT / "web/ui/tokens.css")
        return super().translate_path(path)


@pytest.fixture
def workweb_preview():
    """Serve WorkWeb as a plain static directory: the demo-only entry."""
    handler = functools.partial(_QuietStaticHandler, directory=str(REPOSITORY_ROOT / "WorkWeb"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        thread.join(5)
        server.server_close()
        assert not thread.is_alive(), "WorkWeb preview server leaked its thread"


@contextmanager
def _serve_workweb(tmp_path, model, omniweave_mode="off", **instance_options):
    app = http_app(tmp_path, model=model, omniweave_mode=omniweave_mode, **instance_options)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(128)
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                loop="omni.adapters.platform.runtime.event_loop:create_event_loop",
                log_config=None,
                access_log=False,
            )
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 120
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            assert server.started, "WorkWeb development server failed to start"
            yield origin, (tmp_path / "run/owner.token").read_text(encoding="utf-8").strip()
        finally:
            server.should_exit = True
            thread.join(15)
            assert not thread.is_alive(), "WorkWeb server leaked its runtime"


@pytest.fixture
def workweb_server(tmp_path):
    with _serve_workweb(tmp_path, LocalModel()) as value:
        yield value


def wait_workweb_json(request, url, headers, check, timeout=90):
    deadline = time.monotonic() + timeout
    while True:
        response = request.get(url, headers=headers)
        assert response.ok, response.text()
        value = response.json()
        if check(value):
            return value
        if time.monotonic() >= deadline:
            pytest.fail("The instance did not reach the expected state")
        time.sleep(0.15)


@pytest.fixture
def workweb_approval_server(tmp_path):
    with _serve_workweb(tmp_path, MemoryApprovalModel()) as value:
        yield value


@pytest.fixture
def workweb_slow_server(tmp_path):
    with _serve_workweb(tmp_path, SlowModel()) as value:
        yield value


@pytest.fixture
def workweb_delegation_server(tmp_path):
    with _serve_workweb(tmp_path, DelegatingModel()) as value:
        yield value


@pytest.fixture
def workweb_clarify_server(tmp_path):
    with _serve_workweb(tmp_path, ClarifyingModel()) as value:
        yield value


@pytest.fixture
def workweb_todo_server(tmp_path):
    with _serve_workweb(tmp_path, TodoModel()) as value:
        yield value


@pytest.fixture
def workweb_two_session_server(tmp_path):
    with _serve_workweb(tmp_path, TwoSessionClarifyModel()) as value:
        yield value


@pytest.fixture
def workweb_dispatch_server(tmp_path):
    with _serve_workweb(tmp_path, DispatchArtifactModel(), omniweave_mode="dispatch") as value:
        yield value


@pytest.fixture
def workweb_second_dispatch_server(tmp_path):
    with _serve_workweb(tmp_path, DispatchSecondArtifactModel(), omniweave_mode="dispatch") as value:
        yield value


@pytest.fixture
def workweb_two_agent_server(tmp_path):
    with _serve_workweb(tmp_path, TwoSessionClarifyModel()) as value:
        yield value


def configure_fixture_model(page, origin, token, agent_id=None):
    """Point the isolated instance's model profile at the offline fixture model."""
    headers = {"Authorization": f"Bearer {token}"}
    agents = page.request.get(f"{origin}/api/v1/agents", headers=headers).json()["items"]
    for aid in [agent_id] if agent_id else [agent["id"] for agent in agents]:
        base = f"{origin}/api/v1/agents/{aid}"
        settings = page.request.get(base + "/settings", headers=headers).json()
        url = base + "/configurations/" + settings["value"]["model_profile_id"]
        profile = page.request.get(url, headers=headers).json()
        response = page.request.put(
            url,
            headers=headers,
            data={
                "name": profile["name"],
                "enabled": True,
                "revision": profile["revision"],
                "value": {**profile["value"], "model": "fixture"},
            },
        )
        assert response.ok, response.text()
    return agents


def wait_api_run(page, base, headers, run_id, states, timeout=90):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = page.request.get(f"{base}/runs/{run_id}", headers=headers).json()
        if last["state"] in states:
            return last
        time.sleep(0.05)
    raise AssertionError(last)


@pytest.mark.parametrize(
    "viewport,theme",
    [
        ((1440, 900), "light"),
        ((1920, 1080), "dark"),
        ((1024, 768), "light"),
        ((768, 1024), "dark"),
        ((430, 932), "light"),
        ((390, 844), "dark"),
    ],
)
def test_deliverable_preview_and_conversation_navigation(ui_browser, workweb_preview, viewport, theme):
    origin = workweb_preview
    width, height = viewport
    context = ui_browser.new_context(viewport={"width": width, "height": height}, reduced_motion="reduce")
    try:
        page = context.new_page()
        errors = []
        requests = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: requests.append(request.url))
        page.goto(f"{origin}/ui/?theme={theme}")
        expect(page.locator("body")).to_have_attribute("data-runtime", "preview")
        expect(page.get_by_role("heading", name="整理明天的待办")).to_be_visible()
        expect(page.locator("html")).to_have_attribute("data-theme", theme)
        expect(page.locator(".brand-name")).to_have_text("OmniOperator")
        expect(page.locator(".brand-description")).to_have_count(0)
        expect(page.locator("#connection-status")).to_have_text("本地演示")
        expect(page.locator("#session-head .reading-column")).to_have_count(0)
        expect(page.locator("body")).not_to_contain_text("校园助手")
        expect(page.locator("#view-location")).to_have_text("主会话")
        expect(page.locator("#thread-log .message-user .message-copy").first).to_have_count(1)
        expect(page.locator("#session-ticket")).to_have_text("Ticket 演示 · 目标 v1")
        expect(page.locator("#worker-total")).to_have_text("2 个 Worker")
        expect(page.locator("#task-total")).to_have_text("3 项任务")
        expect(page.locator("#session-approval-link")).to_have_text("1 项待审批")
        chain = page.locator(".message-assistant .chain").first
        disclosure = chain.get_by_role("button", name="调用过程", exact=False)
        expect(disclosure).to_have_attribute("aria-expanded", "false")
        disclosure.press("Enter")
        expect(chain.locator(".chain-tool").first).to_have_text("calendar_list")
        expect(chain.locator(".chain-dur").first).to_have_text("2.1s")
        expect(disclosure).to_be_focused()
        disclosure.press("Enter")
        expect(chain.locator(".chain-body")).to_be_hidden()
        # 收起后内容装得下就必须隐藏「回到最新」；窄屏装不下时允许出现，
        # 但点击后必须回底并隐藏。
        overflow = page.evaluate(
            """() => {
              const m = document.querySelector('#messages');
              return m.scrollHeight - m.clientHeight;
            }"""
        )
        jump = page.locator("#jump-latest")
        if overflow <= 36:
            expect(jump).to_be_hidden()
        elif jump.is_visible():
            jump.click()
            expect(jump).to_be_hidden()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        # Agent 侧头像贴左、名字紧随头像，正文/调用链与名字行同左缘；用户侧渐变气泡贴右。
        expect(page.locator("#thread-log .message-assistant .message-avatar").first).to_be_visible()
        expect(page.locator("#thread-log .message-user .message-avatar")).to_have_count(0)
        assert page.locator("#thread-log").evaluate(
            """log => {
              const rect = selector => log.querySelector(selector).getBoundingClientRect();
              const bounds = log.getBoundingClientRect();
              const avatar = rect('.message-assistant .message-avatar');
              const author = rect('.message-assistant .message-author');
              const reply = rect('.message-assistant .message-bubble');
              const chain = rect('.message-assistant .chain');
              const stamp = rect('.message-user .message-time');
              const userBubble = rect('.message-user .message-bubble');
              const foot = rect('.message-user .message-foot');
              return Math.abs(userBubble.right - bounds.right) <= 1 &&
                     foot.top >= userBubble.bottom - 1 &&
                     stamp.top >= userBubble.bottom - 1 &&
                     Math.abs(avatar.left - bounds.left) <= 1 &&
                     author.left >= avatar.right - 1 &&
                     Math.abs(reply.left - chain.left) <= 1 &&
                     Math.abs(reply.left - avatar.left) <= 1;
            }"""
        )

        draft = page.locator("#draft")
        draft.fill("记得核对明天的会议时间")
        page.locator("#thread-log .message-assistant").last.scroll_into_view_if_needed()
        transcript = page.locator("#messages").bounding_box()
        composer = page.locator("#composer").bounding_box()
        assert transcript["y"] + transcript["height"] <= composer["y"] + 1
        assert draft.bounding_box()["y"] + draft.bounding_box()["height"] <= height
        if width <= 900:
            page.locator("#open-artifacts").click()
            expect(page.locator("#close-artifacts")).to_be_focused()
            assert page.locator("#workspace").get_attribute("inert") == ""
        right = page.locator("#artifacts-pane")
        if width > 900:
            page.locator("#open-artifacts").click()
            expect(right).to_be_hidden()
            expect(page.locator("#open-artifacts")).to_have_attribute("aria-expanded", "false")
            page.locator("#open-artifacts").click()
        expect(right.get_by_role("heading", name="产物", exact=True)).to_be_visible()
        expect(right.locator("#artifact-body")).to_contain_text("会议开始时间仍待确认")
        expect(right.get_by_text("工作进展")).to_have_count(0)

        right.get_by_role("button", name="待确认事项").click()
        expect(right.locator("#artifact-body")).to_contain_text("资料归档")
        open_report = right.get_by_role("button", name="打开完整产物")
        open_report.click()
        dialog = page.get_by_role("dialog", name="待确认事项")
        expect(dialog).to_be_visible()
        expect(dialog).to_contain_text("发送前等你确认")
        page.keyboard.press("Escape")
        expect(open_report).to_be_focused()
        if width <= 900:
            page.keyboard.press("Escape")
            expect(page.locator("#open-artifacts")).to_be_focused()
            page.locator("#open-sessions").click()

        page.get_by_role("button", name="周末的出行计划").click()
        expect(page.locator("#session-title")).to_have_text("周末的出行计划")
        expect(page.locator("#messages")).to_contain_text("在下方写一条消息")
        expect(page.locator("#thread-log .chain")).to_have_count(0)
        expect(page.locator("#session-approval")).to_be_hidden()
        expect(right.locator("#artifact-preview")).to_be_hidden()
        if width <= 900:
            page.locator("#open-sessions").click()
        page.get_by_role("button", name="整理明天的待办").click()
        expect(draft).to_have_value("记得核对明天的会议时间")
        if width <= 900:
            page.locator("#open-artifacts").click()
        expect(right.locator("#artifact-title")).to_have_text("待确认事项")
        expect(right.get_by_role("button", name="待确认事项")).to_have_attribute("aria-pressed", "true")
        assert not errors
        assert all(url.startswith(origin) for url in requests)
        assert not any("/api/" in url or url.endswith("/openapi.json") for url in requests)
    finally:
        context.close()


def test_connect_and_send_through_the_v2_api(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = page.request.get(f"{origin}/api/v1/agents", headers=headers).json()["items"]
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        settings = page.request.get(base + "/settings", headers=headers).json()
        url = base + "/configurations/" + settings["value"]["model_profile_id"]
        profile = page.request.get(url, headers=headers).json()
        response = page.request.put(
            url,
            headers=headers,
            data={
                "name": profile["name"],
                "enabled": True,
                "revision": profile["revision"],
                "value": {**profile["value"], "model": "fixture"},
            },
        )
        assert response.ok
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        password = page.locator("#owner-token")
        password.fill("invalid-owner-token")
        page.locator("#connect").click()
        expect(page.locator("#connection-error")).to_contain_text("凭据未通过验证")
        expect(password).to_have_value("")
        password.fill(token)
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(password).to_have_value("")
        assert not page.evaluate(
            "token => Object.values(localStorage).concat(Object.values(sessionStorage)).some(value => value.includes(token))",
            token,
        )

        page.locator("#draft").fill("明天先做哪些事？ <b>样例</b>")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#messages")).to_contain_text("明天先做哪些事？ <b>样例</b>")
        expect(page.locator("#messages")).to_contain_text("verified reply")
        expect(page.locator(".message-user .message-bubble")).to_contain_text("明天先做哪些事")
        expect(page.locator(".message-assistant .message-bubble")).to_contain_text("verified reply")
        expect(page.locator("#messages b")).to_have_count(0)
        expect(page.locator("#thread-log time").first).to_be_visible()
        expect(page.locator(".message-user .message-time")).to_be_visible()
        expect(page.locator(".message-assistant .message-avatar").first).to_be_visible()
        expect(page.locator(".message-assistant .chain-toggle").first).to_contain_text("调用过程")
        expect(page.locator("#artifact-empty")).to_be_visible()
        page.get_by_role("button", name="工作进展").click()
        expect(page.locator("#work-list")).to_contain_text("已完成")
        for name, empty in (
            ("Worker 协作", "这段会话还没有协作分工。"),
            ("任务", "这段会话还没有任务。"),
            ("审批", "当前没有等待你决定的请求。"),
        ):
            page.get_by_role("button", name=name, exact=True).click()
            expect(page.locator("#work-empty")).to_have_text(empty)
        page.get_by_role("button", name="工具与文件", exact=True).click()
        expect(page.locator("#work-more summary")).to_contain_text("实例能力")
    finally:
        context.close()


def test_work_summary_reads_the_selected_ticket_and_approval_scope(ui_browser, workweb_server):
    origin, _ = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        base = "/api/v1/agents/local-agent"
        requests = []
        responses = {
            "/api/v1/version": {"api_version": 1},
            "/api/v1/agents": {"items": [{"id": "local-agent", "name": "小鱼"}]},
            f"{base}/sessions": {"items": [{"id": "main", "title": "今日整理"}, {"id": "past", "title": "过往会话"}]},
            f"{base}/omniweave/main-session": {"session_id": "main", "enabled": True},
            f"{base}/sessions/main/messages": {"items": []},
            f"{base}/sessions/past/messages": {"items": []},
            f"{base}/sessions/main/todos": {"todos": []},
            f"{base}/sessions/past/todos": {"todos": []},
            f"{base}/runs": {"items": [{"id": "main-run", "session_id": "main", "state": "waiting_approval"}]},
            f"{base}/omniweave/sessions/main/tickets": {
                "ticket_id": "test-ticket",
                "goal_version": 2,
                "tasks": [{"key": "organize", "profile": "资料梳理", "state": "waiting_peer"}],
            },
            f"{base}/approvals": {
                "items": [
                    {
                        "id": "other",
                        "run_id": "other-run",
                        "tool": "files_write",
                        "policy_revision": 1,
                        "arguments": {"path": "另一会话的文件.md"},
                    },
                    {
                        "id": "main",
                        "run_id": "main-run",
                        "tool": "files_write",
                        "policy_revision": 1,
                        "arguments": {"path": "行动清单.md"},
                    },
                ],
            },
        }

        def respond(route):
            path = route.request.url.removeprefix(origin).split("?", 1)[0]
            requests.append(path)
            if path in responses:
                route.fulfill(json=responses[path])
            else:
                route.fulfill(status=404)

        page.route("**/api/v1/**", respond)
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill("local-fixture-token")
        page.locator("#connect").click()
        expect(page.locator("#session-ticket")).to_have_text("Ticket test-tic · 目标 v2")
        expect(page.locator("#worker-total")).to_have_text("1 个 Worker")
        expect(page.locator("#task-total")).to_have_text("1 项任务")
        expect(page.locator("#approval-count")).to_have_text("2")
        expect(page.locator("#session-approval-link")).to_have_text("1 项待审批")
        expect(page.locator("#session-approval-description")).to_have_text("写入文件 · 行动清单.md")
        page.locator("#worker-total").click()
        page.get_by_role("button", name="查看详情", exact=True).click()
        detail = page.locator("#worker-detail")
        expect(detail).to_be_visible()
        expect(detail).to_contain_text("资料梳理")
        expect(detail.locator(".message")).to_have_count(0)
        detail.locator(".worker-detail-tabs").get_by_text("执行记录", exact=True).click()
        expect(detail).to_contain_text("等待协作结果")
        assert not any(path.startswith(f"{base}/runs/") for path in requests)
        page.get_by_role("button", name="过往会话", exact=True).click()
        expect(page.locator("#session-title")).to_have_text("过往会话")
        expect(page.locator("#session-ticket")).to_be_empty()
        expect(page.locator("#session-approval")).to_be_hidden()
        expect(page.locator("#approval-count")).to_have_text("2")
    finally:
        context.close()


def test_worker_detail_reads_authorized_dialogue_activity_and_tools(ui_browser, workweb_server):
    origin, _ = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, timezone_id="Asia/Shanghai")
    try:
        page = context.new_page()
        base = "/api/v1/agents/local-agent"
        requests = []
        responses = {
            "/api/v1/version": {"api_version": 1},
            "/api/v1/agents": {"items": [{"id": "local-agent", "name": "小鱼"}]},
            f"{base}/sessions": {"items": [{"id": "main", "title": "委派资料梳理"}]},
            f"{base}/omniweave/main-session": {"session_id": "main", "enabled": False},
            f"{base}/sessions/main/messages": {"items": []},
            f"{base}/sessions/main/todos": {"todos": []},
            f"{base}/approvals": {"items": []},
            f"{base}/runs": {"items": [{"id": "parent-run", "session_id": "main", "state": "succeeded"}]},
            f"{base}/runs/parent-run/delegations": {
                "items": [
                    {"child_run_id": "child-run", "state": "succeeded", "summary": "资料已分类"},
                    {"child_run_id": "redacted-run", "state": "succeeded", "summary_redacted": True},
                ]
            },
            f"{base}/runs/child-run": {
                "id": "child-run",
                "parent_id": "parent-run",
                "session_id": "worker-session",
                "state": "succeeded",
            },
            f"{base}/sessions/worker-session/messages": {
                "items": [
                    {"id": "worker-in", "role": "user", "content": "整理授权文件"},
                    {"id": "worker-out", "role": "assistant", "content": "已列出 <b>分类建议</b>"},
                ]
            },
            f"{base}/runs/child-run/events": {
                "items": [{"kind": "action.completed", "created_at": "2026-11-28T02:15:00+08:00"}],
            },
            f"{base}/runs/child-run/routing": {
                "calls": [
                    {"tools": [{"name": "files_read"}]},
                    {"tools": [{"name": "files_read"}]},
                ]
            },
        }

        def respond(route):
            path = route.request.url.removeprefix(origin).split("?", 1)[0]
            requests.append(path)
            route.fulfill(status=200 if path in responses else 404, json=responses.get(path, {}))

        page.route("**/api/v1/**", respond)
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill("local-fixture-token")
        page.locator("#connect").click()
        page.get_by_role("button", name="Worker 协作", exact=True).click()
        choices = page.locator("#work-list").get_by_role("button", name="查看详情", exact=True)
        choices.first.click()
        detail = page.locator("#worker-detail")
        expect(detail.locator(".message-user")).to_contain_text("整理授权文件")
        expect(detail.locator(".message-assistant")).to_contain_text("已列出 <b>分类建议</b>")
        expect(detail.locator(".message-text b")).to_have_count(0)
        expect(detail.locator("form")).to_have_count(0)

        tabs = detail.locator(".worker-detail-tabs")
        tabs.get_by_text("执行记录", exact=True).click()
        expect(detail.locator(".worker-detail-body")).to_contain_text("02:15")
        tabs.get_by_text("能力", exact=True).click()
        expect(detail.get_by_text("files_read", exact=True)).to_have_count(1)
        detail.get_by_role("button", name="返回 Worker 列表", exact=True).click()
        expect(choices.first).to_be_focused()
        choices.last.click()
        expect(detail).to_be_visible()
        expect(detail.locator(".message")).to_have_count(0)
        assert not any("redacted-run" in path for path in requests)
    finally:
        context.close()


@pytest.mark.parametrize("width", [1440, 390])
def test_conversation_restores_reading_position_and_can_jump_to_latest(ui_browser, workweb_server, width):
    origin, _ = workweb_server
    context = ui_browser.new_context(viewport={"width": width, "height": 844}, reduced_motion="reduce")
    try:
        page = context.new_page()
        base = "/api/v1/agents/local-agent"
        sessions = [{"id": "main", "title": "主会话长记录"}, {"id": "past", "title": "历史长记录"}]
        at = "2026-11-27T21:14:00+08:00"
        threads = {
            session["id"]: [
                {
                    "id": f"{session['id']}-{index}",
                    "role": "user" if index % 2 == 0 else "assistant",
                    "content": f"{session['title']}第 {index} 条。 " + "这是一段可以滚动阅读的较长历史消息。" * 4,
                    "created_at": at,
                }
                for index in range(28)
            ]
            for session in sessions
        }
        responses = {
            "/api/v1/version": {"api_version": 1},
            "/api/v1/agents": {"items": [{"id": "local-agent", "name": "小鱼"}]},
            f"{base}/sessions": {"items": sessions},
            f"{base}/omniweave/main-session": {"session_id": "main", "enabled": False},
            f"{base}/approvals": {"items": []},
            f"{base}/runs": {"items": []},
            f"{base}/sessions/main/todos": {"todos": []},
            f"{base}/sessions/past/todos": {"todos": []},
        }

        def respond(route):
            path = route.request.url.removeprefix(origin).split("?", 1)[0]
            if path.endswith("/messages"):
                route.fulfill(json={"items": threads[path.split("/")[-2]]})
            elif path == f"{base}/turns":
                threads["main"].extend(
                    [
                        {"id": "next-user", "role": "user", "content": "核对一下最新一条记录", "created_at": at},
                        {"id": "next-reply", "role": "assistant", "content": "最新回复已到达", "created_at": at},
                    ]
                )
                route.fulfill(json={"session_id": "main", "run_id": "run-one"})
            elif path == f"{base}/runs/run-one":
                route.fulfill(json={"state": "succeeded"})
            else:
                route.fulfill(status=200 if path in responses else 404, json=responses.get(path, {}))

        def navigate(control):
            if width <= 900:
                page.locator("#open-sessions").click()
            control.click()

        page.route("**/api/v1/**", respond)
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill("local-fixture-token")
        page.locator("#connect").click()
        messages = page.locator("#messages")
        jump = page.locator("#jump-latest")
        at_end = "() => { const m = document.querySelector('#messages'); return m.scrollHeight - m.clientHeight - m.scrollTop < 2; }"
        expect(messages).to_contain_text("主会话长记录第 27 条")
        page.wait_for_function(at_end)
        expect(jump).to_be_hidden()

        messages.evaluate("m => m.scrollTop = 320")
        expect(jump).to_be_visible()
        page.locator("#draft").fill("核对一下最新一条记录")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(messages).to_contain_text("最新回复已到达")
        assert abs(messages.evaluate("m => m.scrollTop") - 320) <= 2

        navigate(page.get_by_role("button", name="历史长记录", exact=True))
        expect(messages).to_contain_text("历史长记录第 27 条")
        page.wait_for_function(at_end)
        messages.evaluate("m => m.scrollTop = 170")
        expect(jump).to_be_visible()
        navigate(page.get_by_role("button", name="主会话长记录", exact=True))
        expect(messages).to_contain_text("最新回复已到达")
        assert abs(messages.evaluate("m => m.scrollTop") - 320) <= 2

        navigation = page.get_by_role("navigation", name="工作区")
        navigate(navigation.get_by_role("button", name="工作进展", exact=True))
        expect(page.locator("#work-title")).to_have_text("工作进展")
        navigate(navigation.get_by_role("button", name="主会话", exact=True))
        expect(jump).to_be_visible()
        assert abs(messages.evaluate("m => m.scrollTop") - 320) <= 2

        jump.press("Enter")
        page.wait_for_function(at_end)
        expect(jump).to_be_hidden()
        assert page.locator("#conversation-view").evaluate("view => view.contains(document.activeElement)")

        navigate(page.get_by_role("button", name="历史长记录", exact=True))
        expect(messages).to_contain_text("历史长记录第 27 条")
        assert abs(messages.evaluate("m => m.scrollTop") - 170) <= 2
    finally:
        context.close()


def test_artifact_preview_coalesces_pending_reads_and_refreshes_new_versions(ui_browser, workweb_server):
    origin, _ = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        base = "/api/v1/agents/local-agent"
        version = 1
        turns = 0
        polls = 0
        pending = []
        responses = {
            "/api/v1/version": {"api_version": 1},
            "/api/v1/agents": {"items": [{"id": "local-agent", "name": "小鱼"}]},
            f"{base}/sessions": {"items": [{"id": "main", "title": "产物版本验收"}]},
            f"{base}/omniweave/main-session": {"session_id": "main", "enabled": False},
            f"{base}/approvals": {"items": []},
            f"{base}/runs": {"items": []},
            f"{base}/sessions/main/todos": {"todos": []},
        }

        def respond(route):
            nonlocal polls, turns, version
            path = route.request.url.removeprefix(origin).split("?", 1)[0]
            if path == f"{base}/sessions/main/messages":
                route.fulfill(
                    json={
                        "items": [
                            {
                                "id": "report-message",
                                "role": "assistant",
                                "content": f"产物回执 {turns}-{polls}",
                                "omniweave_delivery": {
                                    "artifacts": [
                                        {"artifact_id": "report", "name": "行动清单", "version": version},
                                    ]
                                },
                            }
                        ]
                    }
                )
            elif path == f"{base}/omniweave/sessions/main/artifacts/report/content":
                pending.append(route)
            elif path == f"{base}/turns":
                turns += 1
                polls = 0
                version = turns
                route.fulfill(json={"session_id": "main", "run_id": f"turn-{turns}"})
            elif path.startswith(f"{base}/runs/turn-"):
                polls += 1
                route.fulfill(json={"state": "running" if polls == 1 else "succeeded"})
            else:
                route.fulfill(status=200 if path in responses else 404, json=responses.get(path, {}))

        page.route("**/api/v1/**", respond)
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill("local-fixture-token")
        page.locator("#connect").click()
        expect(page.locator("#artifacts-status")).to_have_text("正在打开产物…")

        page.locator("#draft").fill("保留当前产物")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#messages")).to_contain_text("产物回执 1-2")
        assert len(pending) == 1
        pending[0].fulfill(body="第一版内容")
        expect(page.locator("#artifact-body")).to_have_text("第一版内容")

        page.locator("#draft").fill("更新产物版本")
        with page.expect_request("**/artifacts/report/content"):
            page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#messages")).to_contain_text("产物回执 2-2")
        assert len(pending) == 2
        pending[1].fulfill(body="第二版内容")
        expect(page.locator("#artifact-meta")).to_have_text("版本 2")
        expect(page.locator("#artifact-body")).to_have_text("第二版内容")
    finally:
        context.close()


@pytest.mark.parametrize("width", [1440, 760, 390])
def test_topbar_theme_controls_and_workspace_actions(ui_browser, workweb_preview, width):
    origin = workweb_preview
    context = ui_browser.new_context(
        viewport={"width": width, "height": 844}, color_scheme="dark", reduced_motion="reduce"
    )
    try:
        page = context.new_page()
        page.add_init_script("localStorage.setItem('omni_theme', 'dark')")
        page.goto(f"{origin}/ui/?theme=dark&fixture=kept")
        header = page.locator(".topbar")
        group = header.get_by_role("radiogroup", name="主题")
        radios = group.get_by_role("radio")
        dark = group.locator('[data-theme-choice="dark"]')
        light = group.locator('[data-theme-choice="light"]')
        celadon = group.locator('[data-theme-choice="celadon"]')
        html = page.locator("html")

        expect(radios).to_have_count(3)
        expect(dark).to_have_attribute("aria-checked", "true")
        expect(dark).to_have_attribute("tabindex", "0")
        expect(light).to_have_attribute("tabindex", "-1")
        expect(html).to_have_attribute("data-theme", "dark")
        dark.press("ArrowRight")
        expect(light).to_be_focused()
        expect(light).to_have_attribute("aria-checked", "true")
        expect(html).to_have_attribute("data-theme", "light")
        assert "theme=light" in page.url and "fixture=kept" in page.url

        light.press("End")
        expect(celadon).to_be_focused()
        expect(celadon).to_have_attribute("aria-checked", "true")
        expect(html).to_have_attribute("data-theme", "celadon")
        assert "theme=celadon" in page.url
        celadon.press("Home")
        expect(dark).to_be_focused()
        expect(dark).to_have_attribute("aria-checked", "true")
        expect(html).to_have_attribute("data-theme", "dark")
        assert page.evaluate("localStorage.getItem('omni_theme')") == "dark"
        page.goto(f"{origin}/ui/?fixture=kept")
        expect(dark).to_have_attribute("aria-checked", "true")
        expect(html).to_have_attribute("data-theme", "dark")
        assert header.evaluate("header => header.scrollWidth <= header.clientWidth")
        if width <= 900:
            for control in header.locator("button").all():
                bounds = control.bounding_box()
                assert min(bounds["height"], bounds["width"]) >= 36

        header.get_by_role("button", name="工具", exact=True).click()
        expect(page.locator("#work-title")).to_have_text("工具与文件")
        expect(page.locator("#work-title")).to_be_focused()
        settings = header.get_by_role("button", name="设置", exact=True)
        settings.click()
        expect(page.get_by_role("dialog", name="静态预览")).to_be_visible()
        expect(page.locator("#preview-note")).to_contain_text("当前是静态预览")
        expect(page.locator("#preview-facts")).to_contain_text("/workweb/")
        expect(page.locator("#owner-token")).to_be_hidden()
        expect(page.locator("#connect")).to_be_hidden()
        page.emulate_media(color_scheme="light")
        follow = page.get_by_role("button", name="跟随系统主题")
        follow.click()
        expect(follow).to_have_attribute("aria-pressed", "true")
        expect(html).to_have_attribute("data-theme", "light")
        page.emulate_media(color_scheme="dark")
        expect(html).to_have_attribute("data-theme", "dark")
        page.keyboard.press("Escape")
        expect(settings).to_be_focused()
    finally:
        context.close()


@pytest.mark.parametrize("width", [1440, 390])
def test_work_navigation_keeps_deliverables_separate(ui_browser, workweb_preview, width):
    origin = workweb_preview
    context = ui_browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"{origin}/ui/")
        navigation = page.get_by_role("navigation", name="工作区")
        expect(page.locator("#connection-status")).to_have_text("本地演示")
        if width <= 900:
            page.locator("#open-sessions").click()
        navigation.get_by_role("button", name="工作进展", exact=True).click()
        expect(page.locator("#work-title")).to_have_text("工作进展")
        expect(page.locator("#work-title")).to_be_focused()
        expect(page.locator("#view-location")).to_have_text("工作进展")
        pages = (
            ("工作进展", "晚间回顾与待办整理"),
            ("Worker 协作", "日程核对"),
            ("任务", "核对会议开始时间"),
            ("审批", "写入文件"),
            ("工具与文件", "明天的行动清单"),
        )
        for name, content in pages:
            if width <= 900:
                page.locator("#open-sessions").click()
            navigation.get_by_role("button", name=name, exact=True).click()
            expect(page.locator("#work-title")).to_have_text(name)
            expect(page.locator("#work-list")).to_contain_text(content)

        page.locator("#work-list").get_by_role("button", name="打开", exact=True).first.click()
        expect(page.get_by_role("dialog", name="明天的行动清单")).to_be_visible()
        page.keyboard.press("Escape")
        if width <= 900:
            page.locator("#open-sessions").click()
        navigation.get_by_role("button", name="审批", exact=True).click()
        page.get_by_role("button", name="允许一次").click()
        dialog = page.get_by_role("dialog", name="允许这一次操作？")
        expect(dialog).to_be_visible()
        expect(page.locator("#approval-cancel")).to_be_focused()
        page.locator("#approval-confirm").click()
        expect(page.locator("#work-status")).to_have_text("已记录这次允许。")
        expect(page.locator("#work-empty")).to_be_visible()
        expect(page.locator("#approval-count")).to_be_hidden()
        if width <= 900:
            page.locator("#open-sessions").click()
        navigation.get_by_role("button", name="主会话", exact=True).click()
        expect(page.locator("#session-approval-link")).to_be_hidden()
        expect(page.locator("#thread-log .message-assistant .message-text")).to_contain_text("整理了明天的行动清单")
        expect(page.locator("#thread-log .chain-meta")).to_have_text("· 4 步 · 2 次工具调用")
        expect(page.locator("#artifacts-pane")).not_to_contain_text("写入文件")
        assert not errors
    finally:
        context.close()


def test_instance_entry_completes_a_real_turn_and_refresh_reads_it_back(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900}, timezone_id="Asia/Shanghai")
    try:
        page = context.new_page()
        errors = []
        posts = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: posts.append(request) if request.method == "POST" else None)
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        headers = {"Authorization": f"Bearer {token}"}

        page.goto(origin)
        expect(page).to_have_url(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#session-head")).to_be_visible()
        expect(page.locator("body")).not_to_contain_text("整理明天的待办")
        expect(page.locator("#thread-log .message")).to_have_count(0)
        expect(page.locator("#messages-empty")).to_be_visible()
        expect(page.locator("#session-head .reading-column")).to_have_count(0)

        draft = page.locator("#draft")
        draft.fill("把今天的三件事理出来")
        send = page.get_by_role("button", name="发送", exact=True)
        expect(send).to_be_enabled()
        send.click()
        expect(page.locator("#thread-log .message-user")).to_contain_text("把今天的三件事理出来")
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
        chain = page.locator("#thread-log .message-assistant .chain").last
        toggle = chain.get_by_role("button", name="调用过程", exact=False)
        expect(toggle).to_have_attribute("aria-expanded", "false")
        toggle.click()
        expect(chain.locator(".chain-label")).to_be_visible()
        expect(chain.locator(".chain-label")).to_have_text("模型调用第 1 步")
        expect(chain.locator(".chain-meta")).to_have_text("· 1 步")
        expect(toggle).to_be_focused()

        assert len(posts) == 1
        body = json.loads(posts[0].post_data)
        assert uuid.UUID(body["key"])
        assert body["session_id"] is None
        assert body["message"] == "把今天的三件事理出来"

        sessions = page.request.get(base + "/sessions", headers=headers).json()["items"]
        assert len(sessions) == 1
        session_id = sessions[0]["id"]
        transcript = page.request.get(f"{base}/sessions/{session_id}/messages", headers=headers).json()["items"]
        assert [row["role"] for row in transcript] == ["user", "assistant"]
        assert transcript[1]["content"] == "verified reply"
        runs = page.request.get(base + "/runs", headers=headers).json()["items"]
        assert len(runs) == 1 and runs[0]["session_id"] == session_id and runs[0]["state"] == "succeeded"

        page.reload()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#thread-log .message-user")).to_contain_text("把今天的三件事理出来")
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
        expect(page.locator("#session-list")).to_contain_text(sessions[0].get("title") or "未命名会话")
        assert not errors
    finally:
        context.close()


def test_instance_entry_falls_back_to_a_manual_owner_token(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.route(
            "**/api/v1/owner-token/local",
            lambda route: route.fulfill(status=403, json={"error": {"code": "local_only"}}),
        )
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("未连接")
        expect(page.locator("#connection-title")).to_have_text("需要手动连接")
        expect(page.locator("#session-head")).to_be_hidden()
        expect(page.locator("body")).not_to_contain_text("整理明天的待办")

        page.get_by_role("button", name="连接实例", exact=True).click()
        dialog = page.get_by_role("dialog", name="连接你的空间")
        expect(dialog).to_be_visible()
        page.locator("#owner-token").fill("invalid-owner-token")
        page.locator("#connect").click()
        expect(page.locator("#connection-error")).to_contain_text("凭据未通过验证")
        expect(page.locator("#connection-title")).to_have_text("凭据未通过验证")
        expect(page.locator("#connection-status")).to_have_text("未连接")
        page.locator("#owner-token").fill(token)
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#session-head")).to_be_visible()
        expect(page.locator("#session-head .reading-column")).to_have_count(0)
        expect(dialog).to_be_hidden()
    finally:
        context.close()


def test_instance_entry_retries_after_a_failed_bootstrap(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        blocked = {"value": True}

        def schema(route):
            if blocked["value"]:
                route.abort()
            else:
                route.continue_()

        page.route("**/openapi.json", schema)
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("未连接")
        expect(page.locator("#connection-title")).to_have_text("暂时连不上实例")
        expect(page.locator("#session-head")).to_be_hidden()

        blocked["value"] = False
        page.get_by_role("button", name="重试连接", exact=True).click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#session-head")).to_be_visible()
    finally:
        context.close()


def test_disconnect_clears_the_workspace_and_reconnects(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")

        page.locator("#draft").fill("断开前的这句话")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")

        page.get_by_role("button", name="设置", exact=True).click()
        page.get_by_role("button", name="断开连接", exact=True).click()
        expect(page.locator("#connection-status")).to_have_text("未连接")
        expect(page.locator("#connection-title")).to_have_text("还没有连接实例")
        expect(page.locator("#thread-log .message")).to_have_count(0)
        expect(page.locator("#session-list li")).to_have_count(0)
        expect(page.locator("#draft")).to_have_value("")
        expect(page.locator("body")).not_to_contain_text("断开前的这句话")

        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill(token)
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#thread-log .message-user")).to_contain_text("断开前的这句话")
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
    finally:
        context.close()


def test_agent_switch_isolates_sessions_and_drafts(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        created = page.request.post(f"{origin}/api/v1/agents", headers=headers, data={"name": "第二空间"})
        assert created.ok
        configure_fixture_model(page, origin, token)
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#workspace-persona")).to_have_text("Default")

        page.locator("#draft").fill("只在第一个空间说的话")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
        page.locator("#draft").fill("这份草稿不应跟到另一个空间")

        page.get_by_role("button", name="设置", exact=True).click()
        select = page.locator("#agent-select")
        expect(select).to_be_visible()
        expect(select.locator("option")).to_have_count(2)
        select.select_option(label="第二空间")
        expect(page.locator("#workspace-persona")).to_have_text("第二空间")
        expect(page.locator("#thread-log .message")).to_have_count(0)
        expect(page.locator("#session-list li")).to_have_count(0)
        expect(page.locator("#draft")).to_have_value("")
        expect(page.locator("body")).not_to_contain_text("只在第一个空间说的话")
        page.keyboard.press("Escape")

        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#agent-select").select_option(label="Default")
        expect(page.locator("#workspace-persona")).to_have_text("Default")
        expect(page.locator("#thread-log .message-user")).to_contain_text("只在第一个空间说的话")
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
        expect(page.locator("#draft")).to_have_value("")
    finally:
        context.close()


def test_collaboration_binding_missing_explains_the_next_step(ui_browser, workweb_server):
    origin, _ = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        base = "/api/v1/agents/local-agent"
        responses = {
            "/api/v1/version": {"api_version": 1},
            "/api/v1/agents": {"items": [{"id": "local-agent", "name": "小鱼"}]},
            f"{base}/sessions": {"items": [{"id": "past", "title": "过去的协作"}]},
            f"{base}/omniweave/main-session": {"session_id": None, "enabled": True},
            f"{base}/sessions/past/messages": {"items": [{"id": "m1", "role": "assistant", "content": "旧记录"}]},
            f"{base}/sessions/past/todos": {"todos": []},
            f"{base}/approvals": {"items": []},
            f"{base}/runs": {"items": []},
            f"{base}/settings": {"revision": 1, "value": {"model_profile_id": ""}},
        }

        def respond(route):
            path = route.request.url.removeprefix(origin).split("?", 1)[0]
            route.fulfill(status=200 if path in responses else 404, json=responses.get(path, {}))

        page.route("**/api/v1/**", respond)
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill("local-fixture-token")
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#workflow-banner")).to_be_visible()
        expect(page.locator("#workflow-banner")).to_contain_text("还没有绑定主会话")
        expect(page.locator("#composer-status")).to_have_text("协作模式已开启，但还没有绑定主会话。")
        expect(page.locator("#send")).to_be_disabled()
        expect(page.locator("#messages")).not_to_contain_text("旧记录")
        page.get_by_role("button", name="过去的协作", exact=True).click()
        expect(page.locator("#messages")).to_contain_text("旧记录")
        expect(page.locator("#send")).to_be_disabled()
        expect(page.locator("#session-head .reading-column")).to_have_count(0)
        page.get_by_role("button", name="到实例设置").click()
        expect(page.locator("#work-title")).to_have_text("配置与运行设置")
        expect(page).to_have_url(f"{origin}/workweb/")
    finally:
        context.close()


def test_model_missing_state_offers_the_settings_action(ui_browser, workweb_server):
    origin, _ = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        base = "/api/v1/agents/local-agent"
        responses = {
            "/api/v1/version": {"api_version": 1},
            "/api/v1/agents": {"items": [{"id": "local-agent", "name": "小鱼"}]},
            f"{base}/sessions": {"items": []},
            f"{base}/omniweave/main-session": {"session_id": None, "enabled": False},
            f"{base}/approvals": {"items": []},
            f"{base}/runs": {"items": []},
            f"{base}/settings": {"revision": 1, "value": {"model_profile_id": "default-model"}},
            f"{base}/configurations/default-model": {
                "name": "Default model",
                "enabled": True,
                "value": {"model": ""},
            },
        }

        def respond(route):
            path = route.request.url.removeprefix(origin).split("?", 1)[0]
            route.fulfill(status=200 if path in responses else 404, json=responses.get(path, {}))

        page.route("**/api/v1/**", respond)
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="连接实例", exact=True).click()
        page.locator("#owner-token").fill("local-fixture-token")
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#model-banner")).to_be_visible()
        expect(page.locator("#model-banner")).to_contain_text("启用模型后即可发送消息")
        page.get_by_role("button", name="配置模型", exact=True).click()
        expect(page.locator("#settings-dialog")).to_be_visible()
        page.get_by_role("button", name="关闭设置", exact=True).click()
        expect(page.locator("#model-settings-link")).to_be_focused()
        expect(page.locator("#draft")).to_be_enabled()
        page.locator("#draft").fill("先记下这句话")
        expect(page.locator("#send")).to_be_disabled()
        expect(page.locator("#composer-status")).to_have_text("")
    finally:
        context.close()


def test_no_agent_state_offers_native_creation_and_retry(ui_browser, workweb_server):
    origin, _ = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        base = "/api/v1/agents/local-agent"
        state = {"agents": []}
        responses = {
            "/api/v1/version": {"api_version": 1},
            f"{base}/sessions": {"items": []},
            f"{base}/omniweave/main-session": {"session_id": None, "enabled": False},
            f"{base}/approvals": {"items": []},
            f"{base}/runs": {"items": []},
            f"{base}/settings": {"revision": 1, "value": {"model_profile_id": ""}},
        }

        def respond(route):
            path = route.request.url.removeprefix(origin).split("?", 1)[0]
            if path == "/api/v1/agents":
                route.fulfill(json={"items": state["agents"]})
                return
            route.fulfill(status=200 if path in responses else 404, json=responses.get(path, {}))

        page.route("**/api/v1/**", respond)
        # Let the real local bootstrap through so the gate reaches the workspace.
        page.route("**/api/v1/owner-token/local", lambda route: route.continue_())
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-title")).to_have_text("实例里还没有 Agent 空间")
        expect(page.locator("#connection-status")).to_have_text("等待创建 Agent")
        expect(page.get_by_role("button", name="新建空间", exact=True)).to_be_visible()
        expect(page.locator('a[href^="/v2/"]')).to_have_count(0)
        expect(page.locator("#connection-retry")).to_be_visible()
        expect(page.locator("#session-head")).to_be_hidden()

        state["agents"] = [{"id": "local-agent", "name": "小鱼"}]
        page.get_by_role("button", name="重新检查", exact=True).click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#workspace-persona")).to_have_text("小鱼")
        expect(page.locator("#session-head")).to_be_visible()
    finally:
        context.close()


def test_unconfirmed_send_keeps_its_key_across_a_session_switch(ui_browser, workweb_server):
    origin, _ = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        base = "/api/v1/agents/local-agent"
        state = {"fail": True, "posts": []}
        threads = {"main": [], "past": []}
        responses = {
            "/api/v1/version": {"api_version": 1},
            "/api/v1/agents": {"items": [{"id": "local-agent", "name": "小鱼"}]},
            f"{base}/sessions": {"items": [{"id": "main", "title": "今日整理"}, {"id": "past", "title": "过去的会话"}]},
            f"{base}/omniweave/main-session": {"session_id": "main", "enabled": False},
            f"{base}/sessions/main/todos": {"todos": []},
            f"{base}/sessions/past/todos": {"todos": []},
            f"{base}/approvals": {"items": []},
            f"{base}/runs": {"items": []},
            f"{base}/settings": {"revision": 1, "value": {"model_profile_id": "model"}},
            f"{base}/configurations/model": {
                "name": "Default model",
                "enabled": True,
                "value": {"model": "fixture"},
            },
        }

        def respond(route):
            path = route.request.url.removeprefix(origin).split("?", 1)[0]
            if path == f"{base}/turns":
                body = json.loads(route.request.post_data)
                state["posts"].append(body)
                if state["fail"]:
                    route.abort()
                    return
                threads[body["session_id"]].extend(
                    [
                        {"id": "turn-user", "role": "user", "content": body["message"]},
                        {"id": "turn-reply", "role": "assistant", "content": "这次已经收到"},
                    ]
                )
                route.fulfill(json={"session_id": body["session_id"], "run_id": "run-retry"})
                return
            if path.endswith("/messages"):
                route.fulfill(json={"items": threads[path.split("/")[-2]]})
                return
            if path == f"{base}/runs/run-retry":
                route.fulfill(json={"state": "succeeded"})
                return
            route.fulfill(status=200 if path in responses else 404, json=responses.get(path, {}))

        page.route("**/api/v1/**", respond)
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="连接实例", exact=True).click()
        page.locator("#owner-token").fill("local-fixture-token")
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")

        page.locator("#draft").fill("还没确认的那句话")
        page.get_by_role("button", name="发送", exact=True).click()
        # W04.3 队列语义后失败发送会入队接管：最终态两种文案都可能稳定出现，断言共同前缀。
        expect(page.locator("#composer-status")).to_contain_text("发送结果待确认。")
        expect(page.locator("#draft")).to_have_value("还没确认的那句话")

        page.get_by_role("button", name="过去的会话", exact=True).click()
        expect(page.locator("#session-title")).to_have_text("过去的会话")
        expect(page.locator("#draft")).to_have_value("")
        page.get_by_role("button", name="今日整理", exact=True).click()
        expect(page.locator("#draft")).to_have_value("还没确认的那句话")

        state["fail"] = False
        # W04.3 队列语义后 uncertain 失败由队列接管：composer 点击是新消息新键，
        # 原幂等键由队列条目保留——用 queue-send 显式重发验证跨会话键保留。
        page.locator("#queue-send").click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("这次已经收到")
        assert len(state["posts"]) == 2
        assert state["posts"][0]["key"] == state["posts"][1]["key"]
        assert state["posts"][0]["message"] == "还没确认的那句话"
        assert state["posts"][0]["session_id"] == "main"
        assert state["posts"][1]["session_id"] == "main"
    finally:
        context.close()


def test_session_approval_allows_a_real_memory_write_and_rereads(ui_browser, workweb_approval_server):
    origin, token = workweb_approval_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        receipt = page.request.post(
            base + "/turns",
            headers=headers,
            data={"key": "approval-ui", "message": USER_MEMORY_TEXT, "mode": "agent"},
        ).json()
        wait_api_run(page, base, headers, receipt["run_id"], {"waiting_approval"})

        events_url = base + f"/runs/{receipt['run_id']}/events"
        reads = 0

        def read_events(route):
            nonlocal reads
            reads += 1
            if reads == 1:
                route.fulfill(json={"items": []})
            else:
                route.continue_(url=route.request.url.replace("limit=100", "limit=5", 1))

        # 让首个快照为空，并把后续真实事件拆页，验证终态能补齐工具结果。
        page.route(events_url + "?*", read_events)
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#session-approval")).to_be_visible()
        # 决定置顶：审批面板显示在消息流之前，长对话打开主会话先看到需要决定的事。
        assert page.evaluate(
            "(() => { const d = document.getElementById('session-decisions');"
            " const m = document.getElementById('thread-log');"
            " return Boolean(d && m && (d.compareDocumentPosition(m) & Node.DOCUMENT_POSITION_FOLLOWING)); })()"
        )
        expect(page.locator("#session-approval-description")).to_contain_text("保存记忆")
        expect(page.locator("#session-approval-scope")).to_contain_text("只执行这一次")
        expect(page.locator("#approval-count")).to_have_text("1")
        expect(page.locator("#stop")).to_be_visible()
        expect(page.locator(".message-live .chain-empty")).to_have_text("等待调用记录…")

        page.locator("#approval-allow").click()
        dialog = page.get_by_role("dialog", name="允许这一次操作？")
        expect(dialog).to_be_visible()
        expect(page.locator("#approval-cancel")).to_be_focused()
        expect(page.locator("#approval-dialog-arguments")).to_contain_text(MEMORY_QUOTE)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#approval-confirm").click()
        expect(page.locator("#session-notice")).to_contain_text("已记录这次允许")
        expect(page.locator("#thread-log .message-assistant")).to_contain_text(MEMORY_REPLY)
        expect(page.locator("#session-state")).to_have_count(0)
        expect(page.locator("#session-approval")).to_be_hidden()
        expect(page.locator("#stop")).to_be_hidden()

        assert page.request.get(base + "/approvals", headers=headers).json()["items"] == []
        final = page.request.get(base + f"/runs/{receipt['run_id']}", headers=headers).json()
        assert final["state"] == "succeeded"
        memory = page.request.get(base + "/memory", headers=headers).json()["items"]
        assert any(row["content"] == "用户周三下午有空" for row in memory)

        chain = page.locator("#thread-log .message-assistant .chain").last
        chain.locator(".chain-toggle").click()
        expect(chain.locator(".chain-meta")).to_have_text("· 3 步 · 1 次工具调用")
        tool_row = chain.locator(".chain-step").filter(has=page.locator(".chain-tool"))
        expect(tool_row.locator(".chain-tool")).to_have_text("memory_remember")
        expect(tool_row.locator(".chain-args")).to_contain_text("用户周三下午有空")
        events = page.request.get(events_url + "?limit=100", headers=headers).json()["items"]
        settled = [row for row in events if row["kind"] == "action.completed"]
        assert settled, events
        assert any(isinstance(row["data"].get("elapsed_ms"), int) for row in settled)
        expect(tool_row.locator(".chain-dur")).not_to_be_empty()
        expect(tool_row.locator(".chain-row")).to_have_attribute("data-state", "ok")
        tool_row.locator(".chain-row-toggle").click()
        expect(tool_row.locator(".chain-detail")).to_be_visible()
        expect(tool_row.locator(".chain-detail")).to_contain_text("参数指纹 sha256:")
        expect(tool_row.locator(".chain-detail")).to_contain_text("副作用")

        page.unroute(events_url + "?*", read_events)
        page.get_by_role("button", name="工作进展", exact=True).click()
        expect(page.locator("#work-title")).to_have_text("工作进展")
        page.locator("#work-board .board-toggle").first.click()
        page.locator("#work-board").get_by_text("查看执行记录").first.click()
        expect(page.locator("#work-board")).to_contain_text("动作已完成")
        expect(page.locator("#work-board")).to_contain_text("已完成")
    finally:
        context.close()


def test_short_window_keeps_approval_buttons_reachable(ui_browser, workweb_approval_server):
    origin, token = workweb_approval_server
    context = ui_browser.new_context(viewport={"width": 812, "height": 300})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agent = configure_fixture_model(page, origin, token)[0]["id"]
        base = f"{origin}/api/v1/agents/{agent}"
        receipt = page.request.post(
            base + "/turns",
            headers=headers,
            data={"key": "short-approval-ui", "message": USER_MEMORY_TEXT, "mode": "agent"},
        ).json()
        wait_api_run(page, base, headers, receipt["run_id"], {"waiting_approval"})
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#session-approval")).to_be_visible()
        for width, height in [(812, 300), (390, 390)]:
            page.set_viewport_size({"width": width, "height": height})
            assert page.evaluate(
                """() => {
                    const clipping = ["#session-decisions", "#conversation-view"]
                      .map(selector => document.querySelector(selector).getBoundingClientRect());
                    const bottom = Math.min(window.innerHeight, ...clipping.map(rect => rect.bottom));
                    return ["#approval-allow", "#approval-deny"].every(selector => {
                      const button = document.querySelector(selector);
                      const rect = button.getBoundingClientRect();
                      const hit = document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2);
                      return rect.height >= 36 && rect.bottom <= bottom + 1 && button.contains(hit);
                    }) && document.documentElement.scrollWidth <= window.innerWidth;
                }"""
            ), (width, height)

        allow = page.locator("#approval-allow")
        allow.press("Enter")
        expect(page.get_by_role("dialog", name="允许这一次操作？")).to_be_visible()
        page.keyboard.press("Escape")
        expect(allow).to_be_focused()
        composer = page.locator("#draft")
        composer.scroll_into_view_if_needed()
        expect(composer).to_be_in_viewport(ratio=1)
    finally:
        context.close()


def test_session_approval_expiration_shows_reason_and_unstarted_tool(ui_browser, tmp_path):
    with _serve_workweb(tmp_path, MemoryApprovalModel()) as (origin, token):
        context = ui_browser.new_context(viewport={"width": 390, "height": 844})
        try:
            page = context.new_page()
            headers = {"Authorization": f"Bearer {token}"}
            agents = configure_fixture_model(page, origin, token)
            base = f"{origin}/api/v1/agents/{agents[0]['id']}"
            page.goto(f"{origin}/workweb/")
            expect(page.locator("#connection-status")).to_have_text("已连接实例")
            page.locator("#chat-mode").select_option("agent")
            page.locator("#draft").fill(USER_MEMORY_TEXT)
            page.get_by_role("button", name="发送", exact=True).click()
            expect(page.locator("#session-approval")).to_be_visible()
            expect(page.locator("#approval-allow")).to_be_enabled()
            expect(page.locator("#session-approval-scope")).to_contain_text("前有效")
            run = page.request.get(base + "/runs", headers=headers).json()["items"][0]
            assert run["state"] == "waiting_approval"

            approvals = page.request.get(base + "/approvals", headers=headers).json()["items"]
            assert len(approvals) == 1 and approvals[0]["run_id"] == run["id"]
            with closing(sqlite3.connect(tmp_path / "data/omni.db", timeout=5)) as connection, connection:
                expired = connection.execute(
                    "UPDATE approvals SET expires_at=? WHERE id=? AND state='pending'",
                    ("2020-01-01T00:00:00.000000+00:00", approvals[0]["id"]),
                )
                assert expired.rowcount == 1
            terminal = wait_api_run(page, base, headers, run["id"], {"interrupted"})
            assert terminal["error_code"] == "approval_expired"
            events = page.request.get(base + f"/runs/{run['id']}/events", headers=headers).json()["items"]
            assert not any(event["kind"] == "action.executing" for event in events)
            expect(page.locator("#session-approval")).to_be_hidden()
            turn = page.locator("#thread-log .message-live")
            expect(turn.locator(".message-run-failure")).to_contain_text("审批已超时")
            expect(turn.locator(".message-run-failure")).to_contain_text("待审批的操作未执行")
            toggle = turn.locator(".chain-toggle")
            if toggle.get_attribute("aria-expanded") == "false":
                toggle.click()
            tool = turn.locator(".chain-args").last
            expect(tool).to_contain_text("审批超时 · 未执行")
            expect(tool).not_to_contain_text("结果待核查")
            expect(turn.locator(".chain-meta")).to_have_text("· 2 步 · 1 项未执行")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            page.reload()
            expect(turn.locator(".message-run-failure")).to_contain_text("审批已超时")
        finally:
            context.close()


def test_session_approval_deny_reports_and_keeps_memory_unchanged(ui_browser, workweb_approval_server):
    origin, token = workweb_approval_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        receipt = page.request.post(
            base + "/turns",
            headers=headers,
            data={"key": "deny-ui", "message": USER_MEMORY_TEXT, "mode": "agent"},
        ).json()
        wait_api_run(page, base, headers, receipt["run_id"], {"waiting_approval"})

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#session-approval")).to_be_visible()
        page.locator("#approval-deny").click()
        expect(page.locator("#session-notice")).to_contain_text("已记录这次拒绝")
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("好的，不记了")
        expect(page.locator("#session-approval")).to_be_hidden()
        assert page.request.get(base + "/approvals", headers=headers).json()["items"] == []
        assert page.request.get(base + "/memory", headers=headers).json()["items"] == []
        final = page.request.get(base + f"/runs/{receipt['run_id']}", headers=headers).json()
        assert final["state"] == "succeeded"
    finally:
        context.close()


def test_stop_cancels_a_running_turn_and_keeps_the_draft(ui_browser, workweb_slow_server):
    origin, token = workweb_slow_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        receipt = page.request.post(
            base + "/turns",
            headers=headers,
            data={"key": "stop-ui", "message": "慢慢想一下", "mode": "agent"},
        ).json()
        wait_api_run(page, base, headers, receipt["run_id"], {"running"})

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#stop")).to_be_visible()
        page.locator("#draft").fill("停止后仍保留的草稿")
        page.locator("#stop").click()
        expect(page.locator("#session-notice")).to_contain_text("已停止")
        expect(page.locator("#draft")).to_have_value("停止后仍保留的草稿")
        expect(page.locator("#stop")).to_be_hidden()

        final = page.request.get(base + f"/runs/{receipt['run_id']}", headers=headers).json()
        assert final["state"] == "cancelled"
    finally:
        context.close()


def test_worker_view_reads_a_real_parent_child_run(ui_browser, workweb_delegation_server):
    origin, token = workweb_delegation_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        receipt = page.request.post(
            base + "/turns",
            headers=headers,
            data={"key": "worker-ui", "message": "整理这些笔记", "mode": "agent"},
        ).json()
        wait_api_run(page, base, headers, receipt["run_id"], {"succeeded"})
        delegations = page.request.get(base + f"/runs/{receipt['run_id']}/delegations", headers=headers).json()["items"]
        assert len(delegations) == 1 and delegations[0]["summary"] == "Child summary: notes classified."

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="Worker 协作", exact=True).click()
        expect(page.locator("#work-title")).to_have_text("Worker 协作")
        expect(page.locator("#work-list")).to_contain_text("协作 Worker 1")
        expect(page.locator("#work-list")).to_contain_text("Child summary: notes classified.")
        page.get_by_role("button", name="查看详情", exact=True).click()
        detail = page.locator("#worker-detail")
        expect(detail).to_be_visible()
        expect(detail.locator(".message-user")).to_contain_text("Delegated task.")
        expect(detail.locator(".message-assistant")).to_contain_text("Child summary: notes classified.")
        expect(detail.locator("form")).to_have_count(0)
        detail.locator(".worker-detail-tabs").get_by_text("执行记录", exact=True).click()
        expect(detail.locator(".worker-detail-body")).to_contain_text("开始处理")
        detail.get_by_role("button", name="返回 Worker 列表", exact=True).click()
        expect(page.locator("#work-list").get_by_role("button", name="查看详情", exact=True)).to_have_count(1)
    finally:
        context.close()


def test_session_clarification_answers_and_resumes(ui_browser, workweb_clarify_server):
    origin, token = workweb_clarify_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        receipt = page.request.post(
            base + "/turns",
            headers=headers,
            data={"key": "clarify-ui", "message": "帮我选一个方案", "mode": "agent"},
        ).json()
        wait_api_run(page, base, headers, receipt["run_id"], {"waiting_approval"})
        pending = page.request.get(base + "/clarifications", headers=headers).json()["items"]
        assert len(pending) == 1 and pending[0]["state"] == "pending"

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#session-clarification")).to_be_visible()
        expect(page.locator("#session-clarification-title")).to_have_text("需要你的回答")
        expect(page.locator("#clarification-questions")).to_contain_text("Which approach should I take?")
        expect(page.locator("#composer-status")).to_have_text("正在等待你的回答。")
        expect(page.locator("#clarification-submit")).to_be_disabled()

        page.locator('#clarification-questions input[value="Alpha (Recommended)"]').check()
        expect(page.locator("#clarification-submit")).to_be_enabled()
        page.locator("#clarification-submit").click()
        expect(page.locator("#session-notice")).to_contain_text("回答已提交")
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("按 Alpha 继续")
        expect(page.locator("#session-clarification")).to_be_hidden()
        expect(page.locator("#session-state")).to_have_count(0)
        assert page.request.get(base + "/clarifications", headers=headers).json()["items"] == []
        final = page.request.get(base + f"/runs/{receipt['run_id']}", headers=headers).json()
        assert final["state"] == "succeeded"
    finally:
        context.close()


def test_session_clarification_can_be_skipped(ui_browser, workweb_clarify_server):
    origin, token = workweb_clarify_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        receipt = page.request.post(
            base + "/turns",
            headers=headers,
            data={"key": "clarify-skip", "message": "帮我选一个方案", "mode": "agent"},
        ).json()
        wait_api_run(page, base, headers, receipt["run_id"], {"waiting_approval"})

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#session-clarification")).to_be_visible()
        page.locator("#clarification-skip").click()
        expect(page.locator("#session-notice")).to_contain_text("已跳过这次提问")
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("这次先不选")
        expect(page.locator("#session-clarification")).to_be_hidden()
        assert page.request.get(base + "/clarifications", headers=headers).json()["items"] == []
        final = page.request.get(base + f"/runs/{receipt['run_id']}", headers=headers).json()
        assert final["state"] == "succeeded"
    finally:
        context.close()


def test_tasks_page_reads_real_session_todos(ui_browser, workweb_todo_server):
    origin, token = workweb_todo_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        receipt = page.request.post(
            base + "/turns",
            headers=headers,
            data={"key": "todos-ui", "message": "把明天的安排列一下", "mode": "agent"},
        ).json()
        wait_api_run(page, base, headers, receipt["run_id"], {"succeeded"})
        todos = page.request.get(base + f"/sessions/{receipt['session_id']}/todos", headers=headers).json()["todos"]
        assert any(row["content"] == "核对会议时间" for row in todos)

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="任务", exact=True).click()
        expect(page.locator("#work-title")).to_have_text("任务")
        expect(page.locator("#work-list")).to_contain_text("核对会议时间")
        expect(page.locator("#work-list")).to_contain_text("待处理")
        expect(page.locator("#work-empty")).to_be_hidden()
    finally:
        context.close()


def test_clarifications_stay_scoped_to_the_selected_session(ui_browser, workweb_two_session_server):
    origin, token = workweb_two_session_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        first = page.request.post(
            base + "/turns",
            headers=headers,
            data={"key": "scope-a", "message": "先看 A 方案", "mode": "agent"},
        ).json()
        wait_api_run(page, base, headers, first["run_id"], {"waiting_approval"})
        second = page.request.post(
            base + "/turns",
            headers=headers,
            data={"key": "scope-b", "message": "再看 B 方案", "mode": "agent"},
        ).json()
        wait_api_run(page, base, headers, second["run_id"], {"waiting_approval"})
        pending = page.request.get(base + "/clarifications", headers=headers).json()["items"]
        assert len(pending) == 2
        by_session = {row["run_id"]: row for row in pending}
        first_question = by_session[first["run_id"]]["questions"][0]["question"]
        second_question = by_session[second["run_id"]]["questions"][0]["question"]
        assert first_question != second_question

        sessions = page.request.get(base + "/sessions", headers=headers).json()["items"]
        first_session = next(row for row in sessions if row["id"] == first["session_id"])
        second_session = next(row for row in sessions if row["id"] == second["session_id"])

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#session-clarification")).to_be_visible()
        page.get_by_role("button", name=first_session["title"], exact=True).click()
        expect(page.locator("#clarification-questions")).to_contain_text(first_question)
        expect(page.locator("#clarification-questions")).not_to_contain_text(second_question)
        page.get_by_role("button", name=second_session["title"], exact=True).click()
        expect(page.locator("#clarification-questions")).to_contain_text(second_question)
        expect(page.locator("#clarification-questions")).not_to_contain_text(first_question)
        assert page.request.get(base + "/clarifications", headers=headers).json()["items"]
    finally:
        context.close()


def wait_dispatch_delivery(page, base, headers, session_id, timeout=120, goal_version=1):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        messages = page.request.get(base + f"/sessions/{session_id}/messages", headers=headers).json()["items"]
        for message in messages:
            delivery = message.get("omniweave_delivery")
            if delivery and delivery.get("goal_version") == goal_version:
                return message
        ticket = page.request.get(base + f"/omniweave/sessions/{session_id}/tickets", headers=headers)
        if ticket.ok:
            last = ticket.json()
        time.sleep(0.1)
    raise AssertionError(last)


def test_dispatch_binding_ticket_worker_and_artifact(ui_browser, workweb_dispatch_server):
    origin, token = workweb_dispatch_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#workflow-banner")).to_be_visible()
        expect(page.locator("#bind-main-session")).to_have_text("新建主会话并绑定")
        expect(page.locator("#send")).to_be_disabled()
        page.locator("#bind-main-session").click()
        expect(page.locator("#session-notice")).to_contain_text("已绑定主会话")
        expect(page.locator("#workflow-banner")).to_be_hidden()

        binding = page.request.get(base + "/omniweave/main-session", headers=headers).json()
        assert binding["enabled"] is True and binding["session_id"]
        session_id = binding["session_id"]

        page.locator("#draft").fill("整理一份交付")
        expect(page.locator("#send")).to_be_enabled()
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log")).to_contain_text("已安排")
        expect(page.locator("#session-ticket")).to_contain_text("Ticket", timeout=60000)
        expect(page.locator("#thread-log")).to_contain_text("OmniWeave 交付", timeout=60000)
        expect(page.locator("#artifact-title")).to_have_text("report", timeout=60000)
        expect(page.locator("#artifact-body")).to_contain_text("交付正文", timeout=60000)
        expect(page.locator("#artifact-shares")).to_contain_text("分享给：check")
        with page.expect_download() as download_info:
            page.get_by_role("button", name="下载", exact=True).click()
        downloaded = download_info.value
        assert downloaded.suggested_filename == "report.txt"
        with open(downloaded.path(), encoding="utf-8") as handle:
            assert "交付正文" in handle.read()
        page.get_by_role("button", name="复制", exact=True).click()
        expect(page.locator("#artifacts-status")).to_contain_text("已复制")
        assert "交付正文" in page.evaluate("navigator.clipboard.readText()")
        delivery = wait_dispatch_delivery(page, base, headers, session_id)
        artifacts = delivery["omniweave_delivery"]["artifacts"]
        assert len(artifacts) == 1 and artifacts[0]["name"] == "report"
        shares_url = base + f"/omniweave/sessions/{session_id}/artifacts/{artifacts[0]['artifact_id']}/shares"
        shares = page.request.get(shares_url, headers=headers).json()
        assert shares["items"] == ["check"]

        page.locator("#revoke-artifact").click()
        expect(page.locator("#artifact-revoke-dialog")).to_be_visible()
        expect(page.locator("#artifact-revoke-reader option")).to_have_count(1)
        page.locator("#artifact-revoke-reader").select_option("check")
        page.locator("#artifact-revoke-confirm").click()
        expect(page.locator("#artifacts-status")).to_contain_text("已撤销对「check」的分享")
        assert page.request.get(shares_url, headers=headers).json()["items"] == []
        expect(page.locator("#artifact-shares")).to_contain_text("未分享给其他读者")

        ticket = page.request.get(base + f"/omniweave/sessions/{session_id}/tickets", headers=headers).json()
        assert ticket["goal_version"] == 1
        expect(page.locator("#revise-goal")).to_be_visible()
        page.locator("#draft").fill("留着的草稿")
        page.locator("#revise-goal").click()
        expect(page.locator("#revise-dialog")).to_be_visible()
        page.locator("#revise-draft").fill("更新交付")
        page.locator("#revise-submit").click()
        expect(page.locator("#revise-dialog")).to_be_hidden()
        expect(page.locator("#draft")).to_have_value("留着的草稿")
        expect(page.locator("#send")).to_be_enabled()
        expect(page.locator("#session-ticket")).to_contain_text("目标 v2", timeout=60000)
        expect(page.locator("#thread-log")).to_contain_text("第 2 版", timeout=60000)
        expect(page.locator("#session-notice")).to_contain_text("第 2 版已交付", timeout=60000)
        expect(page.locator("#artifact-empty")).to_be_visible()
        expect(page.locator("#artifact-title")).to_be_hidden()
        expect(page.locator("#artifact-body")).not_to_contain_text("交付正文")
        revised_delivery = wait_dispatch_delivery(page, base, headers, session_id, goal_version=2)
        assert revised_delivery["omniweave_delivery"]["artifacts"] == []

        page.get_by_role("button", name="Worker 协作", exact=True).click()
        expect(page.locator("#work-list")).to_contain_text("文档")
        expect(page.locator("#work-list")).to_contain_text("核验")
        page.get_by_role("button", name="查看详情", exact=True).first.click()
        expect(page.locator("#worker-detail")).to_contain_text("安全投影")

        page.get_by_role("button", name="任务", exact=True).click()
        expect(page.locator("#work-list")).to_contain_text("report")
        expect(page.locator("#work-list")).to_contain_text("check")
    finally:
        context.close()


def test_dispatch_second_artifact_replaces_delivery(ui_browser, workweb_second_dispatch_server):
    origin, token = workweb_second_dispatch_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.locator("#bind-main-session").click()
        expect(page.locator("#session-notice")).to_contain_text("已绑定主会话")
        session_id = page.request.get(base + "/omniweave/main-session", headers=headers).json()["session_id"]

        page.locator("#draft").fill("整理一份交付")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#artifact-body")).to_contain_text("交付正文", timeout=60000)
        page.locator("#revise-goal").click()
        expect(page.locator("#revise-dialog")).to_be_visible()
        page.locator("#revise-draft").fill("更新交付")
        page.locator("#revise-submit").click()
        expect(page.locator("#session-notice")).to_contain_text("第 2 版已交付", timeout=60000)
        expect(page.locator("#artifact-title")).to_have_text("report")
        expect(page.locator("#artifact-body")).to_contain_text("第二版正文", timeout=60000)
        expect(page.locator("#artifact-body")).to_contain_text("基于第 1 版")
        expect(page.locator("#artifact-body")).not_to_contain_text("交付正文：明天")
        expect(page.locator("#artifact-empty")).to_be_hidden()

        revised = wait_dispatch_delivery(page, base, headers, session_id, goal_version=2)
        artifacts = revised["omniweave_delivery"]["artifacts"]
        assert len(artifacts) == 1 and artifacts[0]["name"] == "report"
    finally:
        context.close()


def test_main_session_binding_failures_stay_in_real_state(ui_browser, workweb_server):
    origin, _ = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        base = "/api/v1/agents/local-agent"
        state = {"status": 409}
        responses = {
            "/api/v1/version": {"api_version": 1},
            "/api/v1/agents": {"items": [{"id": "local-agent", "name": "小鱼"}]},
            f"{base}/sessions": {"items": []},
            f"{base}/omniweave/main-session": {"enabled": True, "session_id": None},
            f"{base}/approvals": {"items": []},
            f"{base}/runs": {"items": []},
            f"{base}/settings": {"revision": 1, "value": {"model_profile_id": ""}},
        }

        def respond(route):
            path = route.request.url.removeprefix(origin).split("?", 1)[0]
            if path == f"{base}/omniweave/main-session" and route.request.method == "PUT":
                route.fulfill(
                    status=state["status"],
                    json={"error": {"code": "owa_dispatch_disabled", "message": "binding refused"}},
                )
                return
            route.fulfill(status=200 if path in responses else 404, json=responses.get(path, {}))

        page.route("**/api/v1/**", respond)
        page.goto(f"{origin}/workweb/")
        page.get_by_role("button", name="连接实例", exact=True).click()
        page.locator("#owner-token").fill("local-fixture-token")
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#workflow-banner")).to_be_visible()
        expect(page.locator("#bind-main-session")).to_have_text("新建主会话并绑定")

        page.locator("#bind-main-session").click()
        expect(page.locator("#session-notice")).to_contain_text("没有开启协作模式")
        expect(page.locator("#workflow-banner")).to_be_visible()
        expect(page.locator("#send")).to_be_disabled()

        state["status"] = 404
        page.locator("#bind-main-session").click()
        expect(page.locator("#session-notice")).to_contain_text("不能作为主会话")
        expect(page.locator("#workflow-banner")).to_be_visible()
    finally:
        context.close()


def test_pending_clarifications_stay_scoped_across_agents(ui_browser, workweb_two_agent_server):
    origin, token = workweb_two_agent_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        created = page.request.post(f"{origin}/api/v1/agents", headers=headers, data={"name": "第二空间"})
        assert created.ok
        agents = configure_fixture_model(page, origin, token)
        by_name = {agent["name"]: agent["id"] for agent in agents}
        assert set(by_name) == {"Default", "第二空间"}
        first_base = f"{origin}/api/v1/agents/{by_name['Default']}"
        second_base = f"{origin}/api/v1/agents/{by_name['第二空间']}"

        first = page.request.post(
            first_base + "/turns",
            headers=headers,
            data={"key": "agent-a", "message": "先看 A 空间", "mode": "agent"},
        ).json()
        wait_api_run(page, first_base, headers, first["run_id"], {"waiting_approval"})
        second = page.request.post(
            second_base + "/turns",
            headers=headers,
            data={"key": "agent-b", "message": "再看 B 空间", "mode": "agent"},
        ).json()
        wait_api_run(page, second_base, headers, second["run_id"], {"waiting_approval"})
        first_question = page.request.get(first_base + "/clarifications", headers=headers).json()["items"][0][
            "questions"
        ][0]["question"]
        second_question = page.request.get(second_base + "/clarifications", headers=headers).json()["items"][0][
            "questions"
        ][0]["question"]
        assert first_question != second_question

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#workspace-persona")).to_have_text("Default")
        expect(page.locator("#session-clarification")).to_be_visible()
        expect(page.locator("#clarification-questions")).to_contain_text(first_question)
        expect(page.locator("#clarification-questions")).not_to_contain_text(second_question)
        expect(page.locator("#thread-log")).to_contain_text("先看 A 空间")
        expect(page.locator("#thread-log")).not_to_contain_text("再看 B 空间")

        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#agent-select").select_option(label="第二空间")
        expect(page.locator("#workspace-persona")).to_have_text("第二空间")
        page.keyboard.press("Escape")
        expect(page.locator("#session-clarification")).to_be_visible()
        expect(page.locator("#clarification-questions")).to_contain_text(second_question)
        expect(page.locator("#clarification-questions")).not_to_contain_text(first_question)
        expect(page.locator("#thread-log")).to_contain_text("再看 B 空间")
        expect(page.locator("#thread-log")).not_to_contain_text("先看 A 空间")

        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#agent-select").select_option(label="Default")
        expect(page.locator("#workspace-persona")).to_have_text("Default")
        page.keyboard.press("Escape")
        expect(page.locator("#clarification-questions")).to_contain_text(first_question)
        expect(page.locator("#clarification-questions")).not_to_contain_text(second_question)
        expect(page.locator("#thread-log")).to_contain_text("先看 A 空间")
    finally:
        context.close()


def test_memory_section_adds_and_forgets_a_real_memory(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        expect(page.locator("#work-title")).to_have_text("工具与文件")
        expect(page.locator("#memory-section")).to_be_visible()
        expect(page.locator("#work-more")).to_contain_text("实例能力")
        expect(page.locator("#work-more")).not_to_contain_text("状态待确认")
        expect(page.locator("#memory-empty")).to_be_visible()
        expect(page.locator("#memory-empty")).to_have_text("还没有长期记忆。")

        page.locator("#memory-add").click()
        expect(page.locator("#memory-add-dialog")).to_be_visible()
        page.locator("#memory-draft").fill("用户喜欢在傍晚散步。")
        page.locator("#memory-add-submit").click()
        expect(page.locator("#memory-add-dialog")).to_be_hidden()
        expect(page.locator("#memory-list")).to_contain_text("用户喜欢在傍晚散步。")
        expect(page.locator("#memory-status")).to_contain_text("已记住一条")

        page.locator("#memory-add").click()
        page.locator("#memory-draft").fill("用户周三下午通常有空。")
        page.locator("#memory-add-submit").click()
        expect(page.locator("#memory-list")).to_contain_text("用户周三下午通常有空。")
        created = page.request.get(base + "/memory", headers=headers).json()["items"]
        assert sorted(row["content"] for row in created) == [
            "用户周三下午通常有空。",
            "用户喜欢在傍晚散步。",
        ]

        page.locator("#memory-list li").first.get_by_role("button", name="忘记").click()
        expect(page.locator("#memory-delete-dialog")).to_be_visible()
        expect(page.locator("#memory-delete-content")).to_have_text("用户喜欢在傍晚散步。")
        page.locator("#memory-delete-confirm").click()
        expect(page.locator("#memory-delete-dialog")).to_be_hidden()
        expect(page.locator("#memory-list")).not_to_contain_text("用户喜欢在傍晚散步。")
        expect(page.locator("#memory-list")).to_contain_text("用户周三下午通常有空。")
        expect(page.locator("#memory-status")).to_contain_text("已忘记这条")
        remaining = page.request.get(base + "/memory", headers=headers).json()["items"]
        assert [row["content"] for row in remaining] == ["用户周三下午通常有空。"]

        page.reload()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        expect(page.locator("#memory-list")).to_contain_text("用户周三下午通常有空。")
        expect(page.locator("#memory-list")).not_to_contain_text("用户喜欢在傍晚散步。")
    finally:
        context.close()


def test_documents_section_creates_opens_edits_and_deletes(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        expect(page.locator("#work-title")).to_have_text("工具与文件")
        expect(page.locator("#document-section")).to_be_visible()
        expect(page.locator("#document-empty")).to_be_visible()
        expect(page.locator("#document-empty")).to_have_text("还没有来源资料。")

        page.locator("#document-add").click()
        expect(page.locator("#document-dialog")).to_be_visible()
        page.locator("#document-name").fill("散步手记")
        page.locator("#document-content").fill("傍晚沿河走一圈，风从东边来。")
        page.locator("#document-save").click()
        expect(page.locator("#document-dialog")).to_be_hidden()
        expect(page.locator("#document-list")).to_contain_text("散步手记")
        expect(page.locator("#documents-status")).to_contain_text("资料已保存")
        created = page.request.get(base + "/documents", headers=headers).json()["items"]
        assert [row["title"] for row in created] == ["散步手记"]

        page.locator("#document-list li").first.get_by_role("button", name="打开").click()
        expect(page.locator("#document-read-dialog")).to_be_visible()
        expect(page.locator("#document-read-title")).to_have_text("散步手记")
        expect(page.locator("#document-read-content")).to_have_text("傍晚沿河走一圈，风从东边来。")
        with page.expect_download() as download_info:
            page.locator("#document-read-download").click()
        downloaded = download_info.value
        assert downloaded.suggested_filename == "散步手记.txt"
        with open(downloaded.path(), encoding="utf-8") as handle:
            assert handle.read() == "傍晚沿河走一圈，风从东边来。"
        page.locator("#document-read-edit").click()
        expect(page.locator("#document-dialog")).to_be_visible()
        expect(page.locator("#document-dialog-title")).to_have_text("编辑资料")
        expect(page.locator("#document-name")).to_have_value("散步手记")
        page.locator("#document-content").fill("傍晚沿河走一圈，风从东边来，路过旧书店。")
        page.locator("#document-save").click()
        expect(page.locator("#document-dialog")).to_be_hidden()
        expect(page.locator("#documents-status")).to_contain_text("资料已更新")

        listing = page.request.get(base + "/documents", headers=headers).json()["items"]
        assert len(listing) == 1 and listing[0]["revision"] == 2
        detail = page.request.get(base + "/documents/" + listing[0]["id"], headers=headers).json()
        assert "旧书店" in detail["content"]

        page.locator("#document-list li").first.get_by_role("button", name="打开").click()
        expect(page.locator("#document-history")).to_contain_text("第 1 版")
        expect(page.locator("#document-history")).to_contain_text("第 2 版")
        expect(page.locator("#document-history")).to_contain_text("当前")
        expect(page.locator("#document-index-status")).to_contain_text("全文索引已就绪")
        page.locator("#document-rebuild-index").click()
        expect(page.locator("#document-index-status")).to_contain_text("已重建")
        page.get_by_role("button", name="查看第 1 版").click()
        expect(page.locator("#document-read-content")).to_have_text("傍晚沿河走一圈，风从东边来。")
        expect(page.locator("#document-read-note")).to_contain_text("只读")
        expect(page.locator("#document-read-edit")).to_be_hidden()
        expect(page.locator("#document-read-latest")).to_be_visible()
        page.locator("#document-read-compare").click()
        expect(page.locator("#document-compare-dialog")).to_be_visible()
        expect(page.locator("#document-compare-old")).to_have_text("傍晚沿河走一圈，风从东边来。")
        expect(page.locator("#document-compare-new")).to_contain_text("旧书店")
        page.locator("#document-compare-done").click()
        expect(page.locator("#document-compare-dialog")).to_be_hidden()
        page.locator("#document-read-latest").click()
        expect(page.locator("#document-read-content")).to_contain_text("旧书店")
        expect(page.locator("#document-read-edit")).to_be_visible()
        page.locator("#document-read-close").click()

        page.locator("#document-list li").first.get_by_role("button", name="删除").click()
        expect(page.locator("#document-delete-dialog")).to_be_visible()
        expect(page.locator("#document-delete-name")).to_have_text("散步手记")
        page.locator("#document-delete-confirm").click()
        expect(page.locator("#document-delete-dialog")).to_be_hidden()
        expect(page.locator("#document-list")).not_to_contain_text("散步手记")
        expect(page.locator("#documents-status")).to_contain_text("已删除这份资料")
        assert page.request.get(base + "/documents", headers=headers).json()["items"] == []

        page.reload()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        expect(page.locator("#document-empty")).to_be_visible()
    finally:
        context.close()


def test_documents_search_reads_real_full_text_results(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        assert page.request.post(
            base + "/documents",
            headers=headers,
            data={"title": "散步手记", "content": "傍晚沿河走一圈，旧书店还亮着灯。", "revision": 0},
        ).ok
        assert page.request.post(
            base + "/documents",
            headers=headers,
            data={"title": "会议备忘", "content": "周三下午讨论下一版界面。", "revision": 0},
        ).ok

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        expect(page.locator("#document-list")).to_contain_text("散步手记")
        expect(page.locator("#document-list")).to_contain_text("会议备忘")

        page.locator("#document-search").fill("旧书店")
        page.locator("#document-search-submit").click()
        expect(page.locator("#document-results")).to_be_visible()
        expect(page.locator("#document-results")).to_contain_text("散步手记")
        expect(page.locator("#document-results")).to_contain_text("旧书店")
        expect(page.locator("#document-results")).not_to_contain_text("会议备忘")
        expect(page.locator("#document-search-status")).to_contain_text("找到 1 条")
        expect(page.locator("#document-list")).to_be_hidden()

        page.locator("#document-results").get_by_role("button", name="打开").click()
        expect(page.locator("#document-read-content")).to_contain_text("旧书店")
        page.locator("#document-read-close").click()

        page.locator("#document-search-clear").click()
        expect(page.locator("#document-results")).to_be_hidden()
        expect(page.locator("#document-list")).to_be_visible()
        expect(page.locator("#document-list")).to_contain_text("散步手记")
        expect(page.locator("#document-list")).to_contain_text("会议备忘")

        page.locator("#document-search").fill("不存在的词")
        page.locator("#document-search-submit").click()
        expect(page.locator("#document-search-status")).to_contain_text("没有找到")
    finally:
        context.close()


def test_owner_display_name_is_local_and_persists(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")

        page.get_by_role("button", name="设置", exact=True).click()
        expect(page.locator("#owner-name-section")).to_be_visible()
        page.locator("#owner-name").fill("小林")
        page.locator("#save-owner-name").click()
        expect(page.locator("#owner-name-status")).to_contain_text("已保存为「小林」")
        page.keyboard.press("Escape")

        page.locator("#draft").fill("今天散步吗？")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
        with page.expect_download() as download_info:
            page.locator("#session-list .session-more").first.click()
            page.get_by_role("menuitem", name="导出会话消息").click()
        with open(download_info.value.path(), encoding="utf-8") as handle:
            assert "小林" in handle.read()
        stored = page.evaluate("() => JSON.stringify(localStorage)")
        assert "小林" in stored
        assert token not in stored

        page.reload()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        with page.expect_download() as download_info:
            page.locator("#session-list .session-more").first.click()
            page.get_by_role("menuitem", name="导出会话消息").click()
        with open(download_info.value.path(), encoding="utf-8") as handle:
            assert "小林" in handle.read()

        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-name").fill("")
        page.locator("#save-owner-name").click()
        expect(page.locator("#owner-name-status")).to_contain_text("默认署名")
        page.keyboard.press("Escape")
        with page.expect_download() as download_info:
            page.locator("#session-list .session-more").first.click()
            page.get_by_role("menuitem", name="导出会话消息").click()
        with open(download_info.value.path(), encoding="utf-8") as handle:
            assert "## 你" in handle.read()
    finally:
        context.close()


def test_documents_imports_a_text_file(ui_browser, workweb_server, tmp_path):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        source = tmp_path / "导入手记.md"
        source.write_text("# 导入手记\n\n这是从文件导入的正文。", encoding="utf-8")

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        with page.expect_file_chooser() as chooser:
            page.locator("#document-import").click()
        chooser.value.set_files(str(source))
        expect(page.locator("#documents-status")).to_contain_text("已导入「导入手记」")
        expect(page.locator("#document-list")).to_contain_text("导入手记")

        listing = page.request.get(base + "/documents", headers=headers).json()["items"]
        assert [row["title"] for row in listing] == ["导入手记"]
        detail = page.request.get(base + "/documents/" + listing[0]["id"], headers=headers).json()
        assert "# 导入手记" in detail["content"] and "这是从文件导入的正文" in detail["content"]

        page.locator("#document-list li").first.get_by_role("button", name="打开").click()
        expect(page.locator("#document-read-content")).to_contain_text("这是从文件导入的正文")
    finally:
        context.close()


def test_settings_switches_the_real_model_profile(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        settings = page.request.get(base + "/settings", headers=headers).json()
        profile = page.request.get(
            base + "/configurations/" + settings["value"]["model_profile_id"], headers=headers
        ).json()
        created = page.request.post(
            base + "/configurations",
            headers=headers,
            data={
                "kind": "model",
                "name": "备用模型",
                "enabled": True,
                "value": {**profile["value"], "model": "fixture"},
            },
        )
        assert created.status == 201, created.text()
        standby_id = created.json()["id"]

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="设置", exact=True).click()
        expect(page.locator("#model-section")).to_be_visible()
        select = page.locator("#model-select")
        expect(select.locator("option")).to_have_count(2)
        select.select_option(label="备用模型")
        page.locator("#switch-model").click()
        expect(page.locator("#model-status")).to_contain_text("已切换到「备用模型」")
        switched = page.request.get(base + "/settings", headers=headers).json()
        assert switched["value"]["model_profile_id"] == standby_id
        page.keyboard.press("Escape")

        page.locator("#draft").fill("切换后的回合")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")

        page.get_by_role("button", name="设置", exact=True).click()
        expect(select.locator("option")).to_have_count(2)
        expect(select).to_have_value(standby_id)
        select.select_option(label="Default model")
        page.locator("#switch-model").click()
        expect(page.locator("#model-status")).to_contain_text("已切换到「Default model」")
        restored = page.request.get(base + "/settings", headers=headers).json()
        assert restored["value"]["model_profile_id"] != standby_id
    finally:
        context.close()


def test_settings_saves_the_agent_persona(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="设置", exact=True).click()
        expect(page.locator("#persona-section")).to_be_visible()
        draft = page.locator("#persona-draft")
        expect(draft).not_to_have_value("")
        persona = "你是一个温柔、话少的朋友，记得用户喜欢傍晚散步。"
        draft.fill(persona)
        page.locator("#save-persona").click()
        expect(page.locator("#persona-status")).to_contain_text("人物设定已保存")
        saved = page.request.get(base + "/settings", headers=headers).json()
        assert saved["value"]["persona"] == persona
        page.keyboard.press("Escape")

        page.locator("#draft").fill("记得我喜欢散步吗？")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")

        page.get_by_role("button", name="设置", exact=True).click()
        expect(page.locator("#persona-draft")).to_have_value(persona)
    finally:
        context.close()


def test_settings_creates_a_model_and_switches_to_it(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="设置", exact=True).click()
        expect(page.locator("#model-select option")).to_have_count(1)
        page.locator("#new-model").click()
        expect(page.locator("#model-dialog")).to_be_visible()
        expect(page.locator("#model-identifier")).to_have_value("fixture")
        page.locator("#model-name").fill("本地测试模型")
        page.locator("#model-create").click()
        expect(page.locator("#model-dialog")).to_be_hidden()
        expect(page.locator("#model-status")).to_contain_text("已创建「本地测试模型」")
        expect(page.locator("#model-select option")).to_have_count(2)

        configs = page.request.get(base + "/configurations", headers=headers).json()["items"]
        created = next(row for row in configs if row["name"] == "本地测试模型")
        page.locator("#model-select").select_option(label="本地测试模型")
        page.locator("#switch-model").click()
        expect(page.locator("#model-status")).to_contain_text("已切换到「本地测试模型」")
        settings = page.request.get(base + "/settings", headers=headers).json()
        assert settings["value"]["model_profile_id"] == created["id"]
        page.keyboard.press("Escape")

        page.locator("#draft").fill("新建模型后的回合")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
    finally:
        context.close()


def test_memory_search_reads_real_agent_memories(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        for content in ("用户喜欢在傍晚散步。", "用户周三下午通常有空。"):
            assert page.request.post(base + "/memory", headers=headers, data={"content": content}).ok

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        expect(page.locator("#memory-list")).to_contain_text("傍晚散步")
        expect(page.locator("#memory-list")).to_contain_text("周三下午")

        page.locator("#memory-search").fill("散步")
        page.locator("#memory-search-submit").click()
        expect(page.locator("#memory-list")).to_contain_text("傍晚散步")
        expect(page.locator("#memory-list")).not_to_contain_text("周三下午")
        expect(page.locator("#memory-search-status")).to_contain_text("找到 1 条")

        page.locator("#memory-search-clear").click()
        expect(page.locator("#memory-list")).to_contain_text("傍晚散步")
        expect(page.locator("#memory-list")).to_contain_text("周三下午")

        page.locator("#memory-search").fill("找不到的词")
        page.locator("#memory-search-submit").click()
        expect(page.locator("#memory-search-status")).to_contain_text("没有找到")
        expect(page.locator("#memory-list")).not_to_contain_text("傍晚散步")
    finally:
        context.close()


def test_settings_disables_a_non_current_model(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        settings = page.request.get(base + "/settings", headers=headers).json()
        current_id = settings["value"]["model_profile_id"]
        profile = page.request.get(base + "/configurations/" + current_id, headers=headers).json()
        created = page.request.post(
            base + "/configurations",
            headers=headers,
            data={
                "kind": "model",
                "name": "待停用模型",
                "enabled": True,
                "value": {**profile["value"], "model": "fixture"},
            },
        )
        assert created.ok

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="设置", exact=True).click()
        expect(page.locator("#model-select option")).to_have_count(2)
        page.locator("#model-select").select_option(label="待停用模型")
        page.locator("#disable-model").click()
        expect(page.locator("#model-disable-dialog")).to_be_visible()
        expect(page.locator("#model-disable-name")).to_contain_text("待停用模型")
        page.locator("#model-disable-confirm").click()
        expect(page.locator("#model-disable-dialog")).to_be_hidden()
        expect(page.locator("#model-status")).to_contain_text("已停用「待停用模型」")
        expect(page.locator("#model-select option")).to_have_count(1)

        page.locator("#disable-model").click()
        expect(page.locator("#model-disable-dialog")).to_be_hidden()
        expect(page.locator("#model-status")).to_contain_text("当前模型不能停用")
    finally:
        context.close()


def test_settings_edits_a_model_name(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        settings = page.request.get(base + "/settings", headers=headers).json()
        current_id = settings["value"]["model_profile_id"]
        profile = page.request.get(base + "/configurations/" + current_id, headers=headers).json()
        created = page.request.post(
            base + "/configurations",
            headers=headers,
            data={
                "kind": "model",
                "name": "待编辑模型",
                "enabled": True,
                "value": {**profile["value"], "model": "fixture"},
            },
        )
        assert created.ok
        standby = created.json()

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="设置", exact=True).click()
        expect(page.locator("#model-select option")).to_have_count(2)
        page.locator("#model-select").select_option(label="待编辑模型")
        page.locator("#edit-model").click()
        expect(page.locator("#model-dialog")).to_be_visible()
        expect(page.locator("#model-dialog-title")).to_have_text("编辑模型")
        expect(page.locator("#model-name")).to_have_value("待编辑模型")
        page.locator("#model-name").fill("改过的模型")
        page.locator("#model-create").click()
        expect(page.locator("#model-dialog")).to_be_hidden()
        expect(page.locator("#model-status")).to_contain_text("已保存「改过的模型」")
        expect(page.locator("#model-select")).to_contain_text("改过的模型")

        configs = page.request.get(base + "/configurations", headers=headers).json()["items"]
        edited = next(row for row in configs if row["id"] == standby["id"])
        assert edited["name"] == "改过的模型"
        settings = page.request.get(base + "/settings", headers=headers).json()
        assert settings["value"]["model_profile_id"] == current_id
    finally:
        context.close()


def test_tools_page_reports_extension_and_mcp_availability(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        expect(page.locator("#integration-section")).to_be_visible()
        expect(page.locator("#extensions-state")).to_contain_text("没有安装扩展")
        expect(page.locator("#mcp-state")).to_contain_text("没有配置 MCP 服务器")
        expect(page.locator("#mcp-runtime")).to_contain_text("运行时 0 个会话")
        expect(page.locator("#mcp-runtime")).to_contain_text("上限 8")
    finally:
        context.close()


def test_tools_page_lists_real_schedules(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        created = page.request.post(
            base + "/schedules",
            headers=headers,
            data={
                "name": "晨间提醒",
                "enabled": False,
                "value": {
                    "kind": "cron",
                    "expression": "0 9 * * *",
                    "timezone": "Asia/Shanghai",
                    "prompt": "提醒我喝水",
                },
            },
        )
        assert created.status == 201

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        expect(page.locator("#schedule-section")).to_be_visible()
        expect(page.locator("#schedule-list")).to_contain_text("晨间提醒")
        expect(page.locator("#schedule-list")).to_contain_text("未启用")
        expect(page.locator("#schedule-list")).to_contain_text("0 9 * * *")
        expect(page.locator("#schedule-list")).to_contain_text("Asia/Shanghai")
        expect(page.locator("#schedule-empty")).to_be_hidden()
    finally:
        context.close()


def test_tools_page_reports_delivery_channels(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        expect(page.locator("#channel-section")).to_be_visible()
        expect(page.locator("#channel-empty")).to_contain_text("还没有配置渠道")
        expect(page.locator("#channel-status")).to_have_text("")
    finally:
        context.close()


def test_tools_page_creates_a_disabled_schedule(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        page.locator("#schedule-add").click()
        expect(page.locator("#schedule-dialog")).to_be_visible()
        page.locator("#schedule-name").fill("午后散步")
        page.locator("#schedule-time").fill("16:30")
        page.locator("#schedule-prompt").fill("提醒我出门走走")
        page.locator("#schedule-create").click()
        expect(page.locator("#schedule-dialog")).to_be_hidden()
        expect(page.locator("#schedule-status")).to_contain_text("已创建「午后散步」")
        expect(page.locator("#schedule-list")).to_contain_text("午后散步")
        expect(page.locator("#schedule-list")).to_contain_text("未启用")
        expect(page.locator("#schedule-list")).to_contain_text("30 16 * * *")

        rows = page.request.get(base + "/schedules", headers=headers).json()["items"]
        created = next(row for row in rows if row["name"] == "午后散步")
        assert created["enabled"] is False
        assert created["value"]["expression"] == "30 16 * * *"
        assert created["value"]["prompt"] == "提醒我出门走走"
    finally:
        context.close()


def test_tools_page_toggles_a_schedule(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        created = page.request.post(
            base + "/schedules",
            headers=headers,
            data={
                "name": "午后散步",
                "enabled": False,
                "value": {
                    "kind": "cron",
                    "expression": "30 16 * * *",
                    "timezone": "Asia/Shanghai",
                    "prompt": "提醒我出门走走",
                },
            },
        )
        assert created.status == 201

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        row = page.locator("#schedule-list .schedule-row", has_text="午后散步")
        expect(row).to_contain_text("未启用")
        row.get_by_role("button", name="启用", exact=True).click()
        expect(page.locator("#schedule-toggle-dialog")).to_be_visible()
        page.locator("#schedule-toggle-confirm").click()
        expect(page.locator("#schedule-status")).to_contain_text("已启用「午后散步」")
        expect(row).to_contain_text("已启用")

        schedules = page.request.get(base + "/schedules", headers=headers).json()["items"]
        enabled = next(item for item in schedules if item["name"] == "午后散步")
        assert enabled["enabled"] is True

        row.get_by_role("button", name="停用", exact=True).click()
        expect(page.locator("#schedule-toggle-dialog")).to_be_visible()
        page.locator("#schedule-toggle-confirm").click()
        expect(page.locator("#schedule-status")).to_contain_text("已停用「午后散步」")
        expect(row).to_contain_text("未启用")
        schedules = page.request.get(base + "/schedules", headers=headers).json()["items"]
        disabled = next(item for item in schedules if item["name"] == "午后散步")
        assert disabled["enabled"] is False
    finally:
        context.close()


def test_tools_page_edits_a_schedule(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        created = page.request.post(
            base + "/schedules",
            headers=headers,
            data={
                "name": "午后散步",
                "enabled": False,
                "value": {
                    "kind": "cron",
                    "expression": "30 16 * * *",
                    "timezone": "Asia/Shanghai",
                    "prompt": "提醒我出门走走",
                },
            },
        )
        assert created.status == 201

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        row = page.locator("#schedule-list .schedule-row", has_text="午后散步")
        row.get_by_role("button", name="编辑", exact=True).click()
        expect(page.locator("#schedule-dialog")).to_be_visible()
        expect(page.locator("#schedule-dialog-title")).to_have_text("编辑计划")
        expect(page.locator("#schedule-name")).to_have_value("午后散步")
        expect(page.locator("#schedule-time")).to_have_value("16:30")
        page.locator("#schedule-name").fill("傍晚散步")
        page.locator("#schedule-time").fill("17:15")
        page.locator("#schedule-prompt").fill("提醒我带水")
        page.locator("#schedule-create").click()
        expect(page.locator("#schedule-dialog")).to_be_hidden()
        expect(page.locator("#schedule-status")).to_contain_text("已保存「傍晚散步」")
        expect(page.locator("#schedule-list")).to_contain_text("傍晚散步")
        expect(page.locator("#schedule-list")).to_contain_text("15 17 * * *")

        rows = page.request.get(base + "/schedules", headers=headers).json()["items"]
        edited = next(item for item in rows if item["name"] == "傍晚散步")
        assert edited["enabled"] is False
        assert edited["value"]["expression"] == "15 17 * * *"
        assert edited["value"]["prompt"] == "提醒我带水"
    finally:
        context.close()


def test_tools_page_deletes_a_schedule(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        created = page.request.post(
            base + "/schedules",
            headers=headers,
            data={
                "name": "午后散步",
                "enabled": False,
                "value": {
                    "kind": "cron",
                    "expression": "30 16 * * *",
                    "timezone": "Asia/Shanghai",
                    "prompt": "提醒我出门走走",
                },
            },
        )
        assert created.status == 201

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        row = page.locator("#schedule-list .schedule-row", has_text="午后散步")
        row.get_by_role("button", name="删除", exact=True).click()
        expect(page.locator("#schedule-delete-dialog")).to_be_visible()
        expect(page.locator("#schedule-delete-name")).to_contain_text("午后散步")
        page.locator("#schedule-delete-confirm").click()
        expect(page.locator("#schedule-delete-dialog")).to_be_hidden()
        expect(page.locator("#schedule-status")).to_contain_text("已删除「午后散步」")
        expect(page.locator("#schedule-list")).not_to_contain_text("午后散步")

        rows = page.request.get(base + "/schedules", headers=headers).json()["items"]
        assert all(item["name"] != "午后散步" for item in rows)
    finally:
        context.close()


def test_tools_page_reads_schedule_history(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        value = {
            "kind": "cron",
            "expression": "30 16 * * *",
            "timezone": "Asia/Shanghai",
            "prompt": "提醒我出门走走",
        }
        created = page.request.post(
            base + "/schedules",
            headers=headers,
            data={"name": "午后散步", "enabled": False, "value": value},
        )
        assert created.status == 201
        schedule = created.json()
        updated = page.request.put(
            base + "/schedules/" + schedule["id"],
            headers=headers,
            data={
                "name": "傍晚散步",
                "enabled": False,
                "revision": schedule["revision"],
                "value": {**value, "expression": "15 17 * * *", "prompt": "提醒我带水"},
            },
        )
        assert updated.ok

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        row = page.locator("#schedule-list .schedule-row", has_text="傍晚散步")
        row.get_by_role("button", name="历史", exact=True).click()
        expect(page.locator("#schedule-history-dialog")).to_be_visible()
        expect(page.locator("#schedule-history-list")).to_contain_text("修订 2")
        expect(page.locator("#schedule-history-list")).to_contain_text("修订 1")
        expect(page.locator("#schedule-history-list")).to_contain_text("午后散步")
        expect(page.locator("#schedule-history-list")).to_contain_text("傍晚散步")
        expect(page.locator("#schedule-occurrence-status")).to_contain_text("还没有运行记录")
        page.locator("#schedule-history-done").click()
        expect(page.locator("#schedule-history-dialog")).to_be_hidden()
    finally:
        context.close()


def test_tools_page_reads_a_real_schedule_occurrence(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        start_at = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=2)).isoformat()
        created = page.request.post(
            base + "/schedules",
            headers=headers,
            data={
                "name": "一次提醒",
                "enabled": True,
                "value": {
                    "kind": "once",
                    "expression": "",
                    "timezone": "UTC",
                    "start_at": start_at,
                    "prompt": "提醒我喝水",
                },
            },
        )
        assert created.status == 201, created.text()
        schedule = created.json()
        deadline = time.monotonic() + 120
        occurrences = []
        while time.monotonic() < deadline:
            occurrences = page.request.get(base + f"/schedules/{schedule['id']}/occurrences", headers=headers).json()[
                "items"
            ]
            if occurrences:
                break
            time.sleep(0.25)
        assert occurrences and occurrences[0]["sequence"] == 1

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        row = page.locator("#schedule-list .schedule-row", has_text="一次提醒")
        row.get_by_role("button", name="历史", exact=True).click()
        expect(page.locator("#schedule-history-dialog")).to_be_visible()
        expect(page.locator("#schedule-occurrence-list")).to_contain_text("第 1 次")
        expect(page.locator("#schedule-occurrence-list")).to_contain_text("运行")
        expect(page.locator("#schedule-occurrence-status")).to_have_text("")
    finally:
        context.close()


def test_tools_page_lists_a_configured_channel(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        created = page.request.post(
            base + "/configurations",
            headers=headers,
            data={
                "kind": "channel",
                "name": "QQ 助手",
                "enabled": True,
                "value": {"driver": "qq"},
            },
        )
        assert created.status == 201, created.text()

        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="工具与文件", exact=True).click()
        expect(page.locator("#channel-section")).to_be_visible()
        expect(page.locator("#channel-list")).to_contain_text("QQ 助手")
        expect(page.locator("#channel-list")).to_contain_text("qq")
        expect(page.locator("#channel-list")).to_contain_text("不可用")
        expect(page.locator("#channel-empty")).to_be_hidden()
    finally:
        context.close()


def test_export_transcript_downloads_real_messages(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.locator("#draft").fill("导出这段对话")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
        expect(page.locator("#session-list .session-more").first).to_be_visible()
        page.locator("#session-list .session-more").first.click()
        expect(page.locator("#session-menu")).to_be_visible()
        with page.expect_download() as download_info:
            page.get_by_role("menuitem", name="导出会话消息").click()
        downloaded = download_info.value
        assert downloaded.suggested_filename.endswith(".md")
        with open(downloaded.path(), encoding="utf-8") as handle:
            content = handle.read()
        assert "导出这段对话" in content
        assert "verified reply" in content
        assert "你" in content
        assert "Agent" in content
        context.grant_permissions(["clipboard-read", "clipboard-write"])
        copy = page.locator("#thread-log .message-user .message-copy").first
        copy.hover()
        copy.click()
        expect(copy).to_have_attribute("title", "已复制到剪贴板")
        assert page.evaluate("navigator.clipboard.readText()") == "导出这段对话"
    finally:
        context.close()


def test_composer_dock_sends_mode_and_reads_turn_skills(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        headers = {"Authorization": f"Bearer {token}"}
        agents = configure_fixture_model(page, origin, token)
        base = f"{origin}/api/v1/agents/{agents[0]['id']}"
        sent = []
        page.route(
            base + "/turns",
            lambda route: (
                sent.append(route.request.post_data_json),
                route.continue_(),
            ),
        )
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator(".dock-meta")).to_contain_text("Enter")
        expect(page.locator("#chat-mode")).to_have_value("auto")
        expect(page.locator("#composer .composer-head")).to_have_count(0)
        # 输入框随工作区自适应：左右贴近边缘、发送键恒定在右下角同一行。
        assert page.evaluate(
            """() => {
              const card = document.querySelector('.composer-card').getBoundingClientRect();
              const ws = document.querySelector('#workspace').getBoundingClientRect();
              const bar = document.querySelector('.dock-bar').getBoundingClientRect();
              const send = document.querySelector('#send').getBoundingClientRect();
              return card.left - ws.left <= 26 && ws.right - card.right <= 26 &&
                     card.width > ws.width * 0.93 &&
                     send.top >= bar.top - 1 && send.bottom <= bar.bottom + 1 &&
                     card.right - send.right <= 14;
            }"""
        )
        wide = page.locator(".composer-card").bounding_box()["width"]
        page.locator("#open-artifacts").click()
        expect(page.locator("#artifacts-pane")).to_be_hidden()
        assert page.locator(".composer-card").bounding_box()["width"] > wide + 100
        page.locator("#open-artifacts").click()
        expect(page.locator("#artifacts-pane")).to_be_visible()

        page.locator("#dock-more").click()
        expect(page.locator("#dock-extra")).to_be_visible()
        expect(page.locator("#dock-more")).to_have_attribute("aria-expanded", "true")
        expect(page.locator("#skill-turn-status")).to_contain_text("这个空间还没有启用的技能。")
        page.locator("#skill-turn-clear").click()
        expect(page.locator("#skill-turn-status")).to_contain_text("已清空")
        page.locator("#dock-more").click()
        expect(page.locator("#dock-extra")).to_be_hidden()

        page.locator("#chat-mode").select_option("retrieval")
        page.locator("#draft").fill("用检索档位回答")
        page.locator("#draft").press("Enter")
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
        assert sent and sent[-1]["mode"] == "retrieval", sent
        assert page.request.get(base + "/sessions", headers=headers).status == 200

        # 「跟随设置」不携带 mode 字段，档位交给空间设置决定。
        page.locator("#chat-mode").select_option("")
        page.locator("#draft").fill("跟随设置发送")
        page.locator("#draft").press("Enter")
        expect(page.locator("#thread-log .message-assistant").nth(1)).to_contain_text("verified reply")
        assert "mode" not in sent[-1], sent[-1]

        page.locator("#draft").fill("第一行")
        page.locator("#draft").press("Shift+Enter")
        page.locator("#draft").type("第二行")
        expect(page.locator("#draft")).to_have_value("第一行\n第二行")
    finally:
        context.close()


def test_run_chain_shows_tier_summary_and_tool_duration(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.locator("#chat-mode").select_option("chat")
        page.locator("#draft").fill("看看调用链")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
        chain = page.locator("#thread-log .message-assistant .chain").last
        chain.locator(".chain-toggle").click()
        expect(chain.locator(".chain-summary")).to_be_visible()
        expect(chain.locator(".chain-summary-text")).to_contain_text("档位 聊天（请求 聊天）")
        # 测试模型不上报用量时按约定显示「未知」，不补 0。
        expect(chain.locator(".chain-summary-text")).to_contain_text("输入 未知")
        expect(chain.locator(".chain-step").first.locator(".chain-args")).to_contain_text("聊天")
        # 开关行、档位摘要行与工具行共用一条左缘，图标列对齐。
        assert page.evaluate(
            """() => {
              const chain = document.querySelector('#thread-log .message-assistant .chain');
              const left = sel => {
                const node = chain.querySelector(sel);
                return node ? node.getBoundingClientRect().left : null;
              };
              const toggle = left('.chain-toggle');
              const summary = left('.chain-summary');
              const row = left('.chain-row');
              const summaryGlyph = left('.chain-summary .chain-glyph');
              const rowGlyph = left('.chain-row .chain-glyph');
              return Math.abs(toggle - summary) <= 1 && Math.abs(summary - row) <= 1 &&
                     Math.abs(summaryGlyph - rowGlyph) <= 1;
            }"""
        )
    finally:
        context.close()


@pytest.mark.parametrize(
    "code,title",
    [
        ("model_quota_exhausted", "模型额度已用完"),
        ("model_provider_rate_limited", "模型暂时限流"),
        ("model_stream_failed", "模型调用失败"),
    ],
)
def test_model_failure_notice_stays_with_its_turn_and_opens_settings(ui_browser, tmp_path, code, title):
    request = "检查模型故障提示"

    class FailingModel(LocalModel):
        async def complete(self, messages, tools, settings):
            if messages[-1]["role"] == "user" and messages[-1]["content"] == request:
                raise BusinessError(code, "provider-only-canary")
            return await super().complete(messages, tools, settings)

    with _serve_workweb(tmp_path, FailingModel()) as (origin, token):
        context = ui_browser.new_context(viewport={"width": 390, "height": 844})
        try:
            page = context.new_page()
            configure_fixture_model(page, origin, token)
            page.goto(f"{origin}/workweb/")
            expect(page.locator("#connection-status")).to_have_text("已连接实例")
            page.locator("#draft").fill(request)
            page.get_by_role("button", name="发送", exact=True).click()

            failed = page.locator("#thread-log .message-live").filter(has_text=title)
            notice = failed.locator(".message-run-failure")
            expect(notice.get_by_text(title, exact=True)).to_be_visible()
            expect(failed.locator(".message-role")).to_have_text("已失败")
            expect(notice).not_to_contain_text("provider-only-canary")
            toggle = failed.locator(".chain-toggle")
            if toggle.get_attribute("aria-expanded") == "false":
                toggle.click()
            expect(failed.locator(".chain-args")).to_contain_text("调用失败")
            toggle.click()
            expect(notice).to_be_visible()

            action = notice.get_by_role("button", name="打开模型设置")
            action.press("Enter")
            expect(page.locator("#model-section")).to_be_visible()
            expect(page.locator("#new-model")).to_be_focused()
            page.keyboard.press("Escape")
            expect(action).to_be_focused()

            page.locator("#draft").fill("继续正常会话")
            page.get_by_role("button", name="发送", exact=True).click()
            expect(page.locator("#thread-log .message-assistant .message-text")).to_have_text("verified reply")
            expect(notice).to_be_visible()

            page.reload()
            expect(notice).to_be_visible()
            expect(page.locator("#thread-log .message-run-failure")).to_have_count(1)
            assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
        finally:
            context.close()


def test_modifier_key_never_outlines_pointer_focused_controls(ui_browser, workweb_server):
    """鼠标点过的正文、会话项与按钮，按修饰键都不该冒出描边；键盘导航仍要有焦点环。"""
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.locator("#draft").fill("正文里点一下")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")

        active_ring = "getComputedStyle(document.activeElement).outlineStyle"
        page.locator("#messages").click(position={"x": 20, "y": 20})
        page.keyboard.press("Shift")
        assert page.evaluate(
            """() => {
              const active = document.activeElement;
              const ring = el => getComputedStyle(el).outlineStyle;
              return active.id === 'messages' && ring(active) === 'none' &&
                     ring(document.querySelector('#workspace')) === 'none';
            }"""
        )

        # 会话项、工作区导航与三点菜单：点选后按住修饰键都不画环。
        page.locator("#session-list > li > button:first-child").first.click()
        for key in ("Shift", "Control", "Alt"):
            page.keyboard.down(key)
            assert page.evaluate(active_ring) == "none", key
            page.keyboard.up(key)
        page.locator(".work-rail button").first.click()
        page.keyboard.press("Shift")
        assert page.evaluate(active_ring) == "none"
        page.get_by_role("button", name="主会话", exact=True).click()
        page.locator("#session-list .session-more").first.click()
        expect(page.locator("#session-menu")).to_be_visible()
        page.keyboard.press("Shift")
        assert page.evaluate(active_ring) == "none"
        page.keyboard.press("Escape")

        # 调用过程开关：点击展开后按住 Shift/Ctrl 也不画环。
        page.locator("#thread-log .chain-toggle").last.click()
        expect(page.locator("#thread-log .chain-summary").last).to_be_visible()
        for key in ("Shift", "Control"):
            page.keyboard.down(key)
            assert page.evaluate(active_ring) == "none", key
            page.keyboard.up(key)

        # 打字时按修饰键，既不打断输入也不让别处冒出描边。
        page.locator("#draft").click()
        page.locator("#draft").fill("换行前")
        page.keyboard.press("Shift")
        assert (
            page.evaluate(
                "getComputedStyle(document.querySelector('#session-list > li > button:first-child')).outlineStyle"
            )
            == "none"
        )

        # 键盘导航必须保留焦点环。
        page.locator("#open-directory").focus()
        page.evaluate("document.documentElement.setAttribute('data-input', 'keyboard')")
        page.keyboard.press("Tab")
        assert page.evaluate(active_ring) == "solid"
    finally:
        context.close()


def test_session_menu_renames_a_real_session(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.locator("#draft").fill("给会话起个名字")
        page.get_by_role("button", name="发送", exact=True).click()
        expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")
        page.locator("#session-list .session-more").first.click()
        page.get_by_role("menuitem", name="重命名").click()
        rename = page.locator(".session-rename")
        expect(rename).to_be_visible()
        rename.fill("周末出行计划")
        rename.press("Enter")
        expect(page.locator("#session-list .session-name").first).to_have_text("周末出行计划")
        expect(page.locator("#session-title")).to_have_text("周末出行计划")
        page.reload()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#session-list .session-name").first).to_have_text("周末出行计划")
        page.locator("#session-list .session-more").first.click()
        page.get_by_role("menuitem", name="重命名").click()
        page.locator(".session-rename").fill("取消的名字")
        page.locator(".session-rename").press("Escape")
        expect(page.locator("#session-list .session-name").first).to_have_text("周末出行计划")
    finally:
        context.close()


def test_assistant_markdown_renders_as_safe_rich_text(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.goto(f"{origin}/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.locator("#draft").fill("显示 markdown")
        page.get_by_role("button", name="发送", exact=True).click()
        body = page.locator(".message-assistant .message-text").last
        expect(body).to_contain_text("重点")
        expect(body.locator("strong")).to_have_text("重点")
        expect(body.locator("code")).to_have_text("code")
        expect(body.locator("li")).to_have_count(2)
        assert "**" not in body.inner_text()
    finally:
        context.close()
