"""W06.2 owner answers/approvals stay bound to the original request and Run."""

from __future__ import annotations

import json
import time

import pytest
from playwright.sync_api import expect
from test_workweb_ui import _serve_workweb, configure_fixture_model

from omni.domain.contracts import Invocation, ModelReply


class DecisionModel:
    def __init__(self):
        self.answers = []

    async def complete(self, messages, tools, settings):
        names = {tool.name for tool in tools}
        if "clarify" not in names:
            return ModelReply("offline auxiliary", cost_micro=0)
        last_user = max(index for index, row in enumerate(messages) if row["role"] == "user")
        title = str(messages[last_user]["content"])
        results = [row for row in messages[last_user:] if row["role"] == "tool"]
        if not results:
            questions = [
                {"question": "选择多个渠道", "choices": ["A", "B", "C"], "multi_select": True},
                {"question": title + "：开放说明"},
                {"question": "可明确跳过的问题"},
                {"question": "可保持未回答的问题"},
            ]
            return ModelReply("", (Invocation("clarify", "clarify", {"questions": questions}),), cost_micro=0)
        if len(results) == 1:
            self.answers.append(str(results[0]["content"]))
            if "no approval" in title:
                return ModelReply("已按回答继续：" + title, cost_micro=0)
            return ModelReply(
                "",
                (
                    Invocation(
                        "remember",
                        "memory_remember",
                        {
                            "content": "用户喜欢周三整理",
                            "quote": "周三整理",
                        },
                    ),
                ),
                cost_micro=0,
            )
        return ModelReply("已按审批决定继续：" + title, cost_micro=0)


@pytest.fixture
def decision_server(tmp_path):
    model = DecisionModel()
    with _serve_workweb(tmp_path, model) as (origin, token):
        yield origin, token, model


def headers(token):
    return {"Authorization": "Bearer " + token}


def get(page, url, token):
    response = page.request.get(url, headers=headers(token))
    assert response.ok, response.text()
    return response.json()


def wait_for(page, predicate, timeout=240):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        page.wait_for_timeout(50)
    raise AssertionError("Expected isolated request/state did not arrive")


def seed(page, base, token, title):
    response = page.request.post(
        base + "/turns",
        headers=headers(token),
        data={
            "key": title,
            "message": title + " 周三整理",
            "mode": "agent",
        },
    )
    assert response.status == 202, response.text()
    receipt = response.json()
    request = wait_for(
        page,
        lambda: next(
            (row for row in get(page, base + "/clarifications", token)["items"] if row["run_id"] == receipt["run_id"]),
            None,
        ),
    )
    return receipt, request


def connect(page, origin):
    page.goto(origin + "/workweb/")
    expect(page.locator("#connection-status")).to_have_text("已连接实例")


def fill_answer(page, value="公开草稿 <img src=x onerror=alert(1)>"):
    page.locator('[data-question-index="1"] textarea').fill(value)


def select_session(page, base, token, identity):
    session = next(row for row in get(page, base + "/sessions", token)["items"] if row["id"] == identity)
    page.locator("#session-list").get_by_role("button", name=session["title"], exact=True).click()


@pytest.fixture
def decision_page(decision_server, ui_browser):
    origin, token, model = decision_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agent = configure_fixture_model(page, origin, token)[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        receipt, request = seed(page, base, token, "A no approval")
        connect(page, origin)
        expect(page.locator("#session-clarification")).to_be_visible()
        yield page, origin, token, base, receipt, request, model
    finally:
        context.close()


@pytest.mark.parametrize("width", [1440, 390])
def test_multi_open_skipped_and_unanswered_resume_original_run(decision_server, ui_browser, width):
    origin, token, model = decision_server
    context = ui_browser.new_context(viewport={"width": width, "height": 844})
    try:
        page = context.new_page()
        agent = configure_fixture_model(page, origin, token)[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        receipt, _request = seed(page, base, token, "structured no approval")
        connect(page, origin)
        expect(page.locator("#clarification-submit")).to_be_disabled()
        assert page.locator("[data-clarification-answer]:checked").count() == 0
        page.locator('input[value="A (Recommended)"]').check()
        page.locator('input[value="C"]').check()
        fill_answer(page, "开放说明：<script>safe text</script>")
        page.locator('[data-skip-question="2"]').check()
        writes = []
        page.on(
            "request",
            lambda request: (
                writes.append(request.url) if request.method == "POST" and request.url.endswith("/turns") else None
            ),
        )
        page.locator("#clarification-submit").click()
        expect(page.locator("#thread-log")).to_contain_text("已按回答继续")
        expect(page.locator("#session-clarification")).to_be_hidden()
        assert len(model.answers) == 1
        lines = model.answers[0].splitlines()
        assert lines[0] == "Clarify submitted."
        assert json.loads(lines[1].split("[answered]: ", 1)[1]) == ["A", "C"]
        assert lines[2].endswith("[answered]: 开放说明：<script>safe text</script>")
        assert lines[3] == "- 可明确跳过的问题 [skipped]: (no answer)"
        assert lines[4] == "- 可保持未回答的问题 [unanswered]: (no answer)"
        assert writes == [] and len(get(page, base + "/runs", token)["items"]) == 1
        assert get(page, base + "/runs/" + receipt["run_id"], token)["state"] == "succeeded"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.locator("#clarification-questions script").count() == 0
    finally:
        context.close()


def test_unknown_answer_requires_explicit_recheck_and_preserves_draft(decision_page):
    page, _origin, token, base, receipt, request, _model = decision_page
    url = "**/clarifications/" + request["id"] + "/respond"
    writes = []

    def failed(route):
        writes.append(route.request.post_data_json)
        route.fulfill(status=503, json={"error": "synthetic unavailable"})

    page.route(url, failed)
    fill_answer(page, "preserved draft")
    page.locator("#clarification-submit").click()
    expect(page.locator("#clarification-status")).to_contain_text("提交结果未确认")
    expect(page.locator('[data-question-index="1"] textarea')).to_be_disabled()
    page.locator("#clarification-form").dispatch_event("submit")
    assert len(writes) == 1
    select_session(page, base, token, receipt["session_id"])
    expect(page.locator('[data-question-index="1"] textarea')).to_have_value("preserved draft")
    expect(page.locator("#clarification-submit")).to_be_disabled()
    page.unroute(url, failed)
    page.locator("#decision-recheck").click()
    expect(page.locator("#clarification-submit")).to_be_enabled()
    assert get(page, base + "/clarifications", token)["items"]
    page.locator("#clarification-submit").click()
    expect(page.locator("#thread-log")).to_contain_text("已按回答继续")
    assert len(writes) == 1


def test_lost_answer_ack_is_reconciled_without_replaying_post(decision_page):
    page, _origin, token, base, receipt, request, _model = decision_page
    writes = []

    def lose_ack(route):
        writes.append(route.request.url)
        response = route.fetch()
        assert response.ok
        route.fulfill(status=503, json={"error": "synthetic lost acknowledgement"})

    page.route("**/clarifications/" + request["id"] + "/respond", lose_ack)
    fill_answer(page)
    page.locator("#clarification-submit").click()
    expect(page.locator("#session-notice")).to_contain_text("结果未确认")
    page.locator("#decision-recheck").click()
    expect(page.locator("#session-clarification")).to_be_hidden()
    wait_for(page, lambda: get(page, base + "/runs/" + receipt["run_id"], token)["state"] == "succeeded")
    assert len(writes) == 1
    assert get(page, base + "/clarifications", token)["items"] == []


def test_successful_answer_with_failed_readback_is_not_reported_as_failed_write(decision_page):
    page, _origin, token, base, receipt, request, _model = decision_page
    after = {"written": False, "writes": 0}

    def respond(route):
        after["writes"] += 1
        response = route.fetch()
        after["written"] = True
        route.fulfill(response=response)

    page.route("**/clarifications/" + request["id"] + "/respond", respond)
    page.route(
        "**/clarifications",
        lambda route: (
            route.fulfill(status=503, json={"error": "synthetic readback unavailable"})
            if after["written"]
            else route.continue_()
        ),
    )
    fill_answer(page)
    page.locator("#clarification-submit").click()
    expect(page.locator("#session-notice")).to_contain_text("回答已提交")
    expect(page.locator("#session-notice")).to_contain_text("回读未完成")
    assert after["writes"] == 1
    assert get(page, base + "/runs/" + receipt["run_id"], token)["state"] == "succeeded"


@pytest.mark.parametrize("code", [409, 410])
def test_refused_answer_retains_original_revision_until_manual_recheck(decision_page, code):
    page, _origin, _token, _base, _receipt, request, _model = decision_page
    writes = []

    def refuse(route):
        writes.append(route.request.post_data_json)
        route.fulfill(status=code, json={"error": "synthetic stale request"})

    page.route("**/clarifications/" + request["id"] + "/respond", refuse)
    fill_answer(page, "original draft")
    page.locator("#clarification-submit").click()
    expect(page.locator("#clarification-status")).to_contain_text("原提交不会重放")
    expect(page.locator("#clarification-submit")).to_be_disabled()
    expect(page.locator('[data-question-index="1"] textarea')).to_have_value("original draft")
    assert writes[0]["revision"] == request["revision"]
    assert writes[0]["policy_revision"] == request["policy_revision"]
    page.locator("#decision-recheck").click()
    expect(page.locator("#clarification-submit")).to_be_enabled()
    assert len(writes) == 1


def test_late_cancel_never_notifies_or_unlocks_another_session(decision_server, ui_browser):
    origin, token, _model = decision_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        agent = configure_fixture_model(page, origin, token)[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        first, first_question = seed(page, base, token, "first no approval")
        second, second_question = seed(page, base, token, "second no approval")
        connect(page, origin)
        select_session(page, base, token, first["session_id"])
        expect(page.locator("#clarification-questions")).to_contain_text("first no approval")
        first_pending, second_pending = [], []
        page.route("**/clarifications/" + first_question["id"] + "/cancel", lambda route: first_pending.append(route))
        page.route(
            "**/clarifications/" + second_question["id"] + "/respond", lambda route: second_pending.append(route)
        )
        page.locator("#clarification-skip").click()
        wait_for(page, lambda: first_pending)
        select_session(page, base, token, second["session_id"])
        expect(page.locator("#clarification-questions")).to_contain_text("second no approval")
        fill_answer(page, "second-only draft")
        page.locator("#clarification-submit").click()
        wait_for(page, lambda: second_pending)
        first_pending[0].continue_()
        wait_for(page, lambda: get(page, base + "/runs/" + first["run_id"], token)["state"] == "succeeded")
        expect(page.locator("#clarification-submit")).to_be_disabled()
        assert "已跳过这次提问" not in page.locator("#session-notice").inner_text()
        page.locator("#clarification-form").dispatch_event("submit")
        assert len(second_pending) == 1
        second_pending[0].continue_()
        expect(page.locator("#thread-log")).to_contain_text("已按回答继续：second no approval")
        assert get(page, base + "/runs/" + second["run_id"], token)["state"] == "succeeded"
    finally:
        context.close()


def test_inline_and_list_share_one_approval_post_and_resume_same_run(decision_server, ui_browser):
    origin, token, _model = decision_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        agent = configure_fixture_model(page, origin, token)[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        receipt, _ = seed(page, base, token, "approval chain")
        connect(page, origin)
        fill_answer(page)
        page.locator("#clarification-submit").click()
        expect(page.locator("#session-approval")).to_be_visible()
        approval = get(page, base + "/approvals", token)["items"][0]
        assert approval["run_id"] == receipt["run_id"]
        pending = []
        page.route("**/approvals/" + approval["id"], lambda route: pending.append(route))
        page.get_by_role("button", name="审批", exact=True).click()
        allow = page.locator("#work-list").get_by_role("button", name="允许一次", exact=True)
        allow.click()
        expect(page.locator("#approval-cancel")).to_be_focused()
        page.keyboard.press("Escape")
        expect(allow).to_be_focused()
        assert pending == []
        page.get_by_role("button", name="主会话", exact=True).click()
        page.locator("#approval-allow").click()
        expect(page.locator("#approval-cancel")).to_be_focused()
        expect(page.locator("#approval-dialog-scope")).to_contain_text(receipt["run_id"])
        page.keyboard.press("Escape")
        expect(page.locator("#approval-allow")).to_be_focused()
        assert pending == []
        page.locator("#approval-allow").click()
        page.locator("#approval-confirm").click()
        wait_for(page, lambda: pending)
        page.get_by_role("button", name="审批", exact=True).click()
        row = page.locator("#work-list li").first
        expect(row).to_contain_text(receipt["run_id"])
        expect(row.get_by_role("button", name="允许一次", exact=True)).to_be_disabled()
        expect(row.get_by_role("button", name="拒绝", exact=True)).to_be_disabled()
        row.get_by_role("button", name="拒绝", exact=True).dispatch_event("click")
        assert len(pending) == 1
        pending[0].continue_()
        wait_for(page, lambda: get(page, base + "/runs/" + receipt["run_id"], token)["state"] == "succeeded")
        expect(page.locator("#work-list li")).to_have_count(0)
        memory = get(page, base + "/memory", token)["items"]
        assert sum(row["content"] == "用户喜欢周三整理" for row in memory) == 1
        assert len(get(page, base + "/runs", token)["items"]) == 1 and len(pending) == 1
    finally:
        context.close()


def test_approval_unknown_requires_recheck_before_an_opposite_decision(decision_server, ui_browser):
    origin, token, _model = decision_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        agent = configure_fixture_model(page, origin, token)[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        receipt, _ = seed(page, base, token, "approval unknown")
        connect(page, origin)
        fill_answer(page)
        page.locator("#clarification-submit").click()
        expect(page.locator("#session-approval")).to_be_visible()
        approval = get(page, base + "/approvals", token)["items"][0]
        writes = []

        def fail(route):
            writes.append(route.request.post_data_json)
            route.fulfill(status=503, json={"error": "synthetic unavailable"})

        url = "**/approvals/" + approval["id"]
        page.route(url, fail)
        page.locator("#approval-deny").click()
        expect(page.locator("#session-approval-status")).to_contain_text("提交结果未确认")
        expect(page.locator("#approval-allow")).to_be_disabled()
        page.get_by_role("button", name="审批", exact=True).click()
        expect(page.locator("#work-list button").first).to_be_disabled()
        page.get_by_role("button", name="主会话", exact=True).click()
        page.unroute(url, fail)
        page.locator("#decision-recheck").click()
        expect(page.locator("#approval-deny")).to_be_enabled()
        assert len(writes) == 1
        page.locator("#approval-deny").click()
        expect(page.locator("#thread-log")).to_contain_text("已按审批决定继续")
        assert get(page, base + "/runs/" + receipt["run_id"], token)["state"] == "succeeded"
        assert get(page, base + "/memory", token)["items"] == []
    finally:
        context.close()


def test_pending_answer_survives_agent_switch_without_unlocking_or_leaking(decision_server, ui_browser):
    origin, token, _model = decision_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        agent = configure_fixture_model(page, origin, token)[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        first, question = seed(page, base, token, "first Agent no approval")
        created = page.request.post(origin + "/api/v1/agents", headers=headers(token), data={"name": "second Agent"})
        assert created.ok
        second = created.json()["id"]
        second_base = origin + "/api/v1/agents/" + second
        configure_fixture_model(page, origin, token, agent_id=second)
        seed(page, second_base, token, "second Agent no approval")
        connect(page, origin)

        def switch(identity):
            page.get_by_role("button", name="设置", exact=True).click()
            page.locator("#agent-select").select_option(identity)
            expect(page.locator("#agent-select")).to_be_enabled()
            page.locator("#close-settings").click()

        switch(agent)
        expect(page.locator("#clarification-questions")).to_contain_text("first Agent no approval")
        pending = []
        page.route("**/clarifications/" + question["id"] + "/respond", lambda route: pending.append(route))
        fill_answer(page, "first Agent private draft")
        page.locator("#clarification-submit").click()
        wait_for(page, lambda: pending)
        switch(second)
        expect(page.locator("#clarification-questions")).to_contain_text("second Agent no approval")
        expect(page.locator('[data-question-index="1"] textarea')).to_have_value("")
        expect(page.locator('[data-question-index="1"] textarea')).to_be_enabled()
        switch(agent)
        expect(page.locator('[data-question-index="1"] textarea')).to_have_value("first Agent private draft")
        expect(page.locator("#clarification-submit")).to_be_disabled()
        page.locator("#clarification-form").dispatch_event("submit")
        assert len(pending) == 1
        switch(second)
        pending[0].continue_()
        wait_for(page, lambda: get(page, base + "/runs/" + first["run_id"], token)["state"] == "succeeded")
        assert "回答已提交" not in page.locator("#session-notice").inner_text()
        assert "first Agent private draft" not in page.locator("#clarification-questions").inner_text()
        expect(page.locator('[data-question-index="1"] textarea')).to_have_value("")
    finally:
        context.close()
