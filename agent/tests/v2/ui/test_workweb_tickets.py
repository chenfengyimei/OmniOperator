"""Select historical Tickets through the owning conversation's public API."""

from __future__ import annotations

import time
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect
from test_workweb_ui import _serve_workweb, _worker_goal, configure_fixture_model
from test_workweb_ui import workweb_dispatch_server as workweb_dispatch_server
from test_workweb_ui import workweb_server as workweb_server

from omni.domain.contracts import Invocation, ModelReply


class HistoryModel:
    """An offline one-task plan; private Worker text must stay off the owner UI."""

    async def complete(self, messages, tools, settings):
        if _worker_goal(messages):
            return ModelReply("PRIVATE_WORKER_BODY", cost_micro=0)
        if "owa_plan" in {tool.name for tool in tools} and messages[-1]["role"] != "tool":
            title = str(next(row["content"] for row in reversed(messages) if row["role"] == "user"))
            if title == "ordinary turn without plan":
                return ModelReply("ordinary reply", cost_micro=0)
            return ModelReply(
                "plan",
                (
                    Invocation(
                        "plan",
                        "owa_plan",
                        {
                            "tasks": [
                                {
                                    "key": "worker",
                                    "goal": "public task for " + title,
                                    "profile": "documentation",
                                    "max_calls": 2,
                                },
                            ]
                        },
                    ),
                ),
                cost_micro=0,
                completion_reason="tool_calls",
            )
        return ModelReply("accepted", cost_micro=0)


@pytest.fixture
def history_server(tmp_path):
    with _serve_workweb(tmp_path, HistoryModel(), omniweave_mode="dispatch") as value:
        yield value


def headers(token):
    return {"Authorization": "Bearer " + token}


def get(page, url, token):
    response = page.request.get(url, headers=headers(token))
    assert response.ok, response.text()
    return response.json()


def seed(page, base, token, session, title, key, goal_update=None):
    response = page.request.post(
        base + "/turns",
        headers=headers(token),
        data={
            "key": key,
            "session_id": session,
            "message": title,
            **({"goal_update": goal_update} if goal_update else {}),
        },
    )
    assert response.status == 202, response.text()
    receipt = response.json()
    query = base + f"/omniweave/sessions/{session}/tickets?run_id=" + receipt["run_id"]
    deadline = time.monotonic() + 180
    last = None
    while time.monotonic() < deadline:
        response = page.request.get(query, headers=headers(token))
        if response.ok:
            last = response.json()
            if (
                last["plan_submitted"]
                and last["tasks"]
                and all(row["state"] in {"succeeded", "failed"} for row in last["tasks"])
            ):
                return receipt, last
        page.wait_for_timeout(50)
    raise AssertionError(last)


def bind(page, base, token):
    response = page.request.put(base + "/omniweave/main-session", headers=headers(token), data={"session_id": None})
    assert response.ok, response.text()
    return response.json()["session_id"]


def connect(page, origin):
    page.goto(origin + "/workweb/")
    expect(page.locator("#connection-status")).to_have_text("已连接实例")


def open_history(page):
    page.locator("#open-directory").click()
    page.locator('[data-feature="chat.omniweave_ticket_options"]').click()
    page.locator(".directory-destination button").click()
    expect(page.locator("#work-title")).to_have_text("Ticket 历史")


@pytest.fixture
def history_page(history_server, ui_browser):
    origin, token = history_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        ordinary = page.request.post(
            base + "/turns",
            headers=headers(token),
            data={
                "key": "ordinary-before-binding",
                "message": "ordinary turn without plan",
            },
        )
        assert ordinary.status == 202
        session = bind(page, base, token)
        first_run, first = seed(page, base, token, session, "first historical goal", "first")
        second_run, second = seed(page, base, token, session, "second historical goal", "second")
        assert first["ticket_id"] != second["ticket_id"]
        connect(page, origin)
        open_history(page)
        expect(page.locator("#ticket-current-id")).to_have_text(second["ticket_id"])
        yield page, origin, token, base, session, first_run, first, second_run, second
    finally:
        context.close()


def test_select_historical_ticket_and_run_and_reopen_same_choice(history_page):
    page, _origin, _token, _base, session, first_run, first, _second_run, second = history_page
    errors = []
    reads = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "request",
        lambda request: reads.append(parse_qs(urlsplit(request.url).query)) if "/tickets?" in request.url else None,
    )
    expect(page.locator("#ticket-select option")).to_have_count(3)
    page.locator("#ticket-select").select_option(first["ticket_id"])
    expect(page.locator("#ticket-current-id")).to_have_text(first["ticket_id"])
    expect(page.locator("#ticket-goal-version")).to_have_text("v1")
    expect(page.locator("#ticket-root-run")).to_have_text(first_run["run_id"])
    expect(page.locator("#ticket-owner")).to_contain_text("空间：Default")
    assert session not in page.url
    assert "PRIVATE_WORKER_BODY" not in page.locator("#ticket-detail").inner_text()
    page.locator("#open-directory").click()
    open_history(page)
    expect(page.locator("#ticket-current-id")).to_have_text(first["ticket_id"])
    page.locator("#ticket-source").select_option("run")
    expect(page.locator("#ticket-selected-run")).to_have_text(first_run["run_id"])
    page.locator("#ticket-select").select_option(first_run["run_id"])
    expect(page.locator("#ticket-current-id")).to_have_text(first["ticket_id"])
    expect(page.locator("#ticket-selected-run")).to_have_text(first_run["run_id"])
    assert all(not ("ticket_id" in query and "run_id" in query) for query in reads)
    assert {"run_id": [first_run["run_id"]]} in reads
    assert {"ticket_id": [first["ticket_id"]]} in reads
    assert first["ticket_id"] != second["ticket_id"] and not errors


def test_old_root_run_resolves_current_goal_version_without_old_private_body(history_page):
    page, _origin, token, base, session, first_run, first, _second_run, _second = history_page
    revised_run, revised = seed(
        page,
        base,
        token,
        session,
        "revised historical goal",
        "revision",
        {
            "ticket_id": first["ticket_id"],
            "expected_goal_version": 1,
        },
    )
    assert revised["ticket_id"] == first["ticket_id"] and revised["goal_version"] == 2
    page.locator("#ticket-refresh").click()
    expect(page.locator("#ticket-select")).to_be_enabled()
    page.locator("#ticket-source").select_option("run")
    page.locator("#ticket-select").select_option(first_run["run_id"])
    expect(page.locator("#ticket-goal-version")).to_have_text("v2")
    expect(page.locator("#ticket-root-run")).to_have_text(revised_run["run_id"])
    expect(page.locator("#ticket-selected-run")).to_have_text(first_run["run_id"])
    assert "PRIVATE_WORKER_BODY" not in page.locator("#ticket-detail").inner_text()


def test_late_detail_never_overwrites_new_ticket_selection(history_page):
    page, _origin, _token, _base, _session, _first_run, first, _second_run, second = history_page
    pending = []
    page.route("**/tickets?ticket_id=" + first["ticket_id"], lambda route: pending.append(route))
    page.locator("#ticket-select").select_option(first["ticket_id"])
    expect(page.locator("#ticket-detail")).to_be_empty()
    expect(page.locator("#ticket-status")).to_contain_text("正在核对归属")
    deadline = time.monotonic() + 120
    while not pending and time.monotonic() < deadline:
        page.wait_for_timeout(25)
    assert len(pending) == 1
    page.locator("#ticket-select").select_option(second["ticket_id"])
    expect(page.locator("#ticket-current-id")).to_have_text(second["ticket_id"])
    pending[0].fulfill(json=first)
    expect(page.locator("#ticket-current-id")).to_have_text(second["ticket_id"])


@pytest.mark.parametrize("status", [403, 404, 503])
def test_failed_selected_read_clears_detail_without_falling_back_to_latest(history_page, status):
    page, _origin, _token, _base, _session, _first_run, first, _second_run, _second = history_page
    page.locator("#ticket-select").select_option(first["ticket_id"])
    expect(page.locator("#ticket-current-id")).to_have_text(first["ticket_id"])
    page.route(
        "**/tickets?ticket_id=" + first["ticket_id"],
        lambda route: route.fulfill(status=status, json={"error": "synthetic failure"}),
    )
    page.locator("#ticket-refresh").click()
    expect(page.locator("#ticket-status")).to_contain_text("旧详情已清除")
    expect(page.locator("#ticket-detail")).to_be_empty()
    assert page.locator("#ticket-current-id").count() == 0


def test_removed_ticket_is_not_silently_replaced_with_latest(history_page):
    page, _origin, token, base, _session, first_run, first, _second_run, _second = history_page
    page.locator("#ticket-select").select_option(first["ticket_id"])
    expect(page.locator("#ticket-current-id")).to_have_text(first["ticket_id"])
    runs = get(page, base + "/runs", token)["items"]
    original = next(row for row in runs if row["id"] == first_run["run_id"])
    deleted = page.request.delete(base + "/messages/" + original["input_message_id"], headers=headers(token))
    assert deleted.ok, deleted.text()
    page.locator("#ticket-refresh").click()
    expect(page.locator("#ticket-status")).to_contain_text("之前选择的目标已不在当前可见范围")
    expect(page.locator("#ticket-detail")).to_be_empty()
    assert first["ticket_id"] not in page.locator("#ticket-select").inner_html()


def test_non_main_session_cannot_read_other_conversation_tickets(history_page):
    page, _origin, token, base, session, _first_run, first, _second_run, _second = history_page
    other = next(row for row in get(page, base + "/sessions", token)["items"] if row["id"] != session)
    page.locator("#session-list").get_by_role("button", name=other["title"], exact=True).click()
    page.locator("#open-ticket-history").click()
    expect(page.locator("#ticket-status")).to_contain_text("当前选择不是协作主会话")
    expect(page.locator("#ticket-detail")).to_be_empty()
    expect(page.locator("#ticket-select option")).to_have_count(1)
    denied = page.request.get(
        base + f"/omniweave/sessions/{other['id']}/tickets?ticket_id=" + first["ticket_id"], headers=headers(token)
    )
    assert denied.status == 404


def test_public_unknown_metadata_is_safe_text_and_does_not_fetch_worker_bodies(history_page):
    page, _origin, _token, _base, _session, _first_run, first, _second_run, _second = history_page
    projected = {
        **first,
        "prior_work": "needs_review",
        "tasks": [
            {
                "key": "<img src=x onerror=alert(1)>",
                "state": "unknown",
                "profile": "coding",
                "profile_version": 1,
                "goal_version": 1,
                "unknown_effect": True,
                "unknown_model_calls": 1,
                "session_id": "PRIVATE_SESSION",
                "result": "PRIVATE_WORKER_BODY",
            }
        ],
        "artifacts": [
            {
                "artifact_id": "public-artifact",
                "name": "<script>bad</script>",
                "version": 3,
                "goal_version": 1,
                "readers": ["check"],
            }
        ],
    }
    page.route("**/tickets?ticket_id=" + first["ticket_id"], lambda route: route.fulfill(json=projected))
    page.locator("#ticket-select").select_option(first["ticket_id"])
    expect(page.locator("#ticket-tasks")).to_contain_text("副作用结果待核查")
    expect(page.locator("#ticket-tasks")).to_contain_text("存在结果未知的模型调用")
    expect(page.locator("#ticket-artifacts")).to_contain_text("当前读者：check")
    assert page.locator("#ticket-detail img, #ticket-detail script").count() == 0
    body = page.locator("#ticket-detail").inner_text()
    assert "PRIVATE_SESSION" not in body and "PRIVATE_WORKER_BODY" not in body


def test_empty_dispatch_history_explains_how_to_populate(history_server, ui_browser):
    origin, token = history_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        agent = get(page, origin + "/api/v1/agents", token)["items"][0]["id"]
        bind(page, origin + "/api/v1/agents/" + agent, token)
        connect(page, origin)
        page.locator("#open-ticket-history").click()
        expect(page.locator("#ticket-status")).to_contain_text("当前会话没有可选的 Ticket")
        expect(page.locator("#ticket-select")).to_be_disabled()
        expect(page.locator("#ticket-detail")).to_be_empty()
    finally:
        context.close()


def test_off_mode_never_claims_to_have_ticket_history(workweb_server, ui_browser):
    origin, token = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        agent = configure_fixture_model(page, origin, token)[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        response = page.request.post(
            base + "/turns", headers=headers(token), data={"key": "off", "message": "ordinary"}
        )
        assert response.status == 202
        connect(page, origin)
        page.locator("#open-ticket-history").click()
        expect(page.locator("#ticket-status")).to_contain_text("当前实例未启用协作派发")
        expect(page.locator("#ticket-detail")).to_be_empty()
    finally:
        context.close()


def test_late_detail_from_another_agent_never_restores_foreign_history(history_page):
    page, origin, token, base, _session, _first_run, first, _second_run, second = history_page
    created = page.request.post(origin + "/api/v1/agents", headers=headers(token), data={"name": "second Agent"})
    assert created.ok
    other = created.json()["id"]
    other_base = origin + "/api/v1/agents/" + other
    configure_fixture_model(page, origin, token, agent_id=other)
    other_session = bind(page, other_base, token)
    _, other_ticket = seed(page, other_base, token, other_session, "second Agent only", "other")
    connect(page, origin)
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#agent-select").select_option(base.rsplit("/", 1)[-1])
    expect(page.locator("#agent-select")).to_be_enabled()
    page.locator("#close-settings").click()
    page.locator("#open-ticket-history").click()
    expect(page.locator("#ticket-current-id")).to_have_text(second["ticket_id"])
    pending = []
    page.route("**/tickets?ticket_id=" + first["ticket_id"], lambda route: pending.append(route))
    page.locator("#ticket-select").select_option(first["ticket_id"])
    expect(page.locator("#ticket-detail")).to_be_empty()
    deadline = time.monotonic() + 120
    while not pending and time.monotonic() < deadline:
        page.wait_for_timeout(25)
    assert pending
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#agent-select").select_option(other)
    expect(page.locator("#agent-select")).to_be_enabled()
    page.locator("#close-settings").click()
    page.locator("#open-ticket-history").click()
    expect(page.locator("#ticket-current-id")).to_have_text(other_ticket["ticket_id"])
    pending[0].fulfill(json=first)
    expect(page.locator("#ticket-current-id")).to_have_text(other_ticket["ticket_id"])
    expect(page.locator("#ticket-owner")).to_contain_text("second Agent")
    assert "first historical goal" not in page.locator("#ticket-section").inner_text()
    rejected = page.request.get(
        other_base + f"/omniweave/sessions/{other_session}/tickets?ticket_id=" + first["ticket_id"],
        headers=headers(token),
    )
    assert rejected.status == 404


def test_selected_run_without_a_selectable_plan_does_not_show_latest_ticket(history_page):
    page, _origin, token, base, session, _first_run, _first, _second_run, _second = history_page
    response = page.request.post(
        base + "/turns",
        headers=headers(token),
        data={
            "key": "no-plan",
            "session_id": session,
            "message": "ordinary turn without plan",
        },
    )
    assert response.status == 202
    run = response.json()["run_id"]
    page.locator("#ticket-refresh").click()
    expect(page.locator("#ticket-select")).to_be_enabled()
    page.locator("#ticket-source").select_option("run")
    page.locator("#ticket-select").select_option(run)
    expect(page.locator("#ticket-status")).to_contain_text("此回合没有可选 Ticket")
    expect(page.locator("#ticket-detail")).to_be_empty()


def test_authentication_loss_clears_ticket_details_and_options(history_page):
    page, _origin, _token, _base, _session, _first_run, first, _second_run, _second = history_page
    page.route(
        "**/tickets?ticket_id=" + first["ticket_id"],
        lambda route: route.fulfill(status=401, json={"error": "unauthenticated"}),
    )
    page.locator("#ticket-select").select_option(first["ticket_id"])
    expect(page.locator("#connection-status")).to_have_text("未连接")
    expect(page.locator("#ticket-detail")).to_be_empty()
    expect(page.locator("#ticket-select option")).to_have_count(1)


def test_mismatched_ticket_response_is_rejected_before_display(history_page):
    page, _origin, _token, _base, _session, _first_run, first, _second_run, second = history_page
    page.route("**/tickets?ticket_id=" + first["ticket_id"], lambda route: route.fulfill(json=second))
    page.locator("#ticket-select").select_option(first["ticket_id"])
    expect(page.locator("#ticket-status")).to_contain_text("数据不符合预期")
    expect(page.locator("#ticket-detail")).to_be_empty()


def test_ticket_artifact_metadata_rechecks_reader_and_permission_scope(workweb_dispatch_server, ui_browser):
    origin, token = workweb_dispatch_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        agent = configure_fixture_model(page, origin, token)[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        session = bind(page, base, token)
        _, ticket = seed(page, base, token, session, "report goal", "artifact")
        assert len(ticket["artifacts"]) == 1
        artifact = ticket["artifacts"][0]
        connect(page, origin)
        open_history(page)
        expect(page.locator("#ticket-artifacts")).to_contain_text("当前读者：check")
        revoked = page.request.delete(
            base + f"/omniweave/sessions/{session}/artifacts/{artifact['artifact_id']}/shares/check",
            headers=headers(token),
        )
        assert revoked.status == 204
        page.locator("#ticket-refresh").click()
        expect(page.locator("#ticket-artifacts")).to_contain_text("无已授权的任务读者")
        # Revoking one Worker reader does not revoke the owner's view. Changing
        # the permission epoch makes the old mandate's artifact unavailable.
        settings = get(page, base + "/settings", token)
        changed = page.request.put(
            base + "/settings",
            headers=headers(token),
            data={
                "revision": settings["revision"],
                "value": {**settings["value"], "disabled_tools": ["publish_artifact"]},
            },
        )
        assert changed.ok
        fresh = get(page, base + f"/omniweave/sessions/{session}/tickets?ticket_id=" + ticket["ticket_id"], token)
        assert fresh["artifacts"] == []
        page.locator("#ticket-refresh").click()
        expect(page.locator("#ticket-artifacts li")).to_have_count(0)
        expect(page.locator("#ticket-detail")).to_contain_text("当前没有获准显示的产物")
    finally:
        context.close()
