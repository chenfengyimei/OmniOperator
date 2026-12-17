"""W06.3 owner action reviews stay bound to the selected proof snapshot.

核查只登记所有者对未知写动作的独立人工观察：提交绑定选中动作的详情快照
（revision/history_epoch/fingerprint/policy），review_id 是本次核查的唯一
提交标识；409 保留草稿不自动重试，结果未知先只读核对再显式重放相同请求；
原始执行状态与副作用保持原样，迟到回执与另一个 Agent 的核查互不污染，
证据正文遗忘后旧内容不再显示。
"""

from __future__ import annotations

import asyncio
import re
import runpy
import socket
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
import uvicorn
from omni_test_support.paths import REPOSITORY_ROOT
from omni_test_support.v2.http import LocalModel
from omni_test_support.v2.v2_action_review_helpers import review_request, seed_unknown
from playwright.sync_api import expect

from omni.composition.http import http_app


@pytest.fixture
def review_server(tmp_path):
    """Isolated WorkWeb instance that also exposes the app for direct seeding."""
    app = http_app(tmp_path, model=LocalModel())
    dev = runpy.run_path(str(REPOSITORY_ROOT / "WorkWeb/dev.py"))
    dev["mount_workweb"](app)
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
            assert server.started, "WorkWeb review server failed to start"
            yield origin, (tmp_path / "run/owner.token").read_text(encoding="utf-8").strip(), app
        finally:
            server.should_exit = True
            thread.join(15)
            assert not thread.is_alive(), "WorkWeb review server leaked its runtime"


def headers(token):
    return {"Authorization": "Bearer " + token}


def get(page, url, token):
    response = page.request.get(url, headers=headers(token))
    assert response.ok, response.text()
    return response.json()


def database_call(app, operation, *, read=False):
    # Playwright's synchronous driver already owns this thread's event loop.
    # Only isolated fixture setup enters the database actor from a short-lived thread.
    database = app.state.runtime.application._db
    with ThreadPoolExecutor(max_workers=1) as bridge:
        return bridge.submit(lambda: asyncio.run((database.read if read else database.write)(operation))).result(
            timeout=10
        )


def seed(page, app, agent, key):
    return database_call(app, lambda unit: seed_unknown(unit, agent, key=key))


def connect(page, origin):
    page.goto(origin + "/workweb/")
    expect(page.locator("#connection-status")).to_have_text("已连接实例")


def switch_agent(page, agent):
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#agent-select").select_option(agent)
    expect(page.locator("#connection-error")).to_contain_text("正在切换")
    expect(page.locator("#connection-error")).to_have_text("")
    page.locator("#close-settings").click()


def open_reviews(page):
    page.locator("#open-directory").click()
    page.locator('[data-feature="chat.action_review"]').click()
    page.locator(".directory-destination button").click()
    expect(page.locator("#work-title")).to_have_text("动作核查")


def endpoint(origin, agent, action, suffix=""):
    return f"{origin}/api/v1/agents/{agent}/actions/{action}/review{suffix}"


def detail_of(page, origin, token, agent, action):
    return get(page, endpoint(origin, agent, action), token)


def select_action(page, action):
    page.locator("#review-select").select_option(action)
    expect(page.locator("#review-detail")).to_contain_text(action)
    expect(page.locator("#review-refresh-detail")).to_be_enabled()


def note(page, evidence, decision="not_applied"):
    page.locator("#review-decision").select_option(decision)
    page.locator("#review-evidence").fill(evidence)


def confirm(page, label="仅登记核查结论"):
    expect(page.locator("#review-confirm-dialog")).to_be_visible()
    expect(page.locator("#review-confirm-cancel")).to_be_focused()
    page.locator("#review-confirm-dialog").get_by_role("button", name=label, exact=True).click()


def wait_for(page, predicate, timeout=240):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        page.wait_for_timeout(50)
    raise AssertionError("Expected isolated request/state did not arrive")


def test_submit_binds_snapshot_and_keeps_original_unknown_intact(review_server, ui_browser):
    origin, token, app = review_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        agent = get(page, origin + "/api/v1/agents", token)["items"][0]["id"]
        base = origin + "/api/v1/agents/" + agent
        turn = seed(page, app, agent, "ui-review-submit")
        action = turn["action_id"]
        initial = detail_of(page, origin, token, agent, action)
        assert initial["eligible"] and initial["revision"] == 0
        connect(page, origin)
        open_reviews(page)
        expect(page.locator("#review-owner")).to_contain_text("空间：")
        select_action(page, action)
        expect(page.locator("#review-original-state")).to_have_text("unknown")
        expect(page.locator("#review-original-effect")).to_have_text("unknown")
        expect(page.locator("#review-section")).not_to_contain_text("private source canary")
        expect(page.locator("#review-section")).not_to_contain_text("argument canary")
        expect(page.locator("#review-section")).not_to_contain_text("private result canary")
        expect(page.locator("#review-submit")).to_be_disabled()
        assert page.locator("#review-section").get_by_role("button", name="重试", exact=True).count() == 0
        posts = []
        page.on(
            "request",
            lambda request: (
                posts.append(request)
                if request.method == "POST" and request.url == endpoint(origin, agent, action)
                else None
            ),
        )
        evidence = "owner checked isolated target; no effect confirmed"
        note(page, evidence)
        page.locator("#review-submit").click()
        expect(page.locator("#review-confirm-dialog")).to_contain_text(action)
        expect(page.locator("#review-confirm-dialog")).to_contain_text("不执行、不重试、不批准原动作")
        page.keyboard.press("Escape")
        expect(page.locator("#review-submit")).to_be_focused()
        assert posts == []
        page.locator("#review-submit").click()
        with page.expect_response(
            lambda response: response.request.method == "POST" and response.url == endpoint(origin, agent, action)
        ) as saved:
            confirm(page)
        assert saved.value.status == 200
        sent = saved.value.request.post_data_json
        assert set(sent) == {
            "review_id",
            "revision",
            "history_epoch",
            "fingerprint",
            "policy",
            "decision",
            "evidence",
        }
        assert re.fullmatch(r"[0-9a-f-]{36}", sent["review_id"]) and sent["review_id"] != str(uuid.UUID(int=0))
        for name in ("revision", "history_epoch", "fingerprint", "policy"):
            assert sent[name] == initial[name], name
        assert sent["decision"] == "not_applied" and sent["evidence"] == evidence
        expect(page.locator("#review-detail")).to_contain_text("独立核查结论：已核实未产生副作用")
        expect(page.locator("#review-original-state")).to_have_text("unknown")
        expect(page.locator("#review-evidence")).to_have_value("")
        final = detail_of(page, origin, token, agent, action)
        assert final["resolved"] and final["review_valid"] and len(final["history"]) == 1
        assert final["state"] == final["effect"] == "unknown" and final["run_state"] == "failed"
        assert final["last_review"]["evidence"] == evidence
        assert len(get(page, base + "/runs", token)["items"]) == 1
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert errors == []
    finally:
        context.close()


def test_conflict_keeps_draft_and_new_submission_uses_new_identity(review_server, ui_browser):
    origin, token, app = review_server
    context = ui_browser.new_context(viewport={"width": 760, "height": 900})
    try:
        page = context.new_page()
        agent = get(page, origin + "/api/v1/agents", token)["items"][0]["id"]
        turn = seed(page, app, agent, "ui-review-conflict")
        action = turn["action_id"]
        initial = detail_of(page, origin, token, agent, action)
        connect(page, origin)
        open_reviews(page)
        select_action(page, action)
        concurrent = context.request.post(
            endpoint(origin, agent, action),
            headers=headers(token),
            data=review_request(initial, "still_unknown", "Concurrent isolated owner observation"),
        )
        assert concurrent.status == 200
        note(page, "draft preserved across conflict")
        page.locator("#review-submit").click()
        with page.expect_response(
            lambda response: response.request.method == "POST" and response.url == endpoint(origin, agent, action)
        ) as rejected:
            confirm(page)
        assert rejected.value.status == 409
        expect(page.locator("#review-detail")).to_have_text("")
        expect(page.locator("#review-history")).to_have_text("")
        expect(page.locator("#review-evidence")).to_have_value("draft preserved across conflict")
        expect(page.locator("#review-status")).to_contain_text("登记未受理")
        expect(page.locator("#review-submit")).to_be_disabled()
        first_identity = rejected.value.request.post_data_json["review_id"]
        page.locator("#review-refresh-detail").click()
        expect(page.locator("#review-detail")).to_contain_text("独立核查结论：核查后仍无法确定")
        note(page, "second conclusion after refresh")
        page.locator("#review-submit").click()
        with page.expect_response(
            lambda response: response.request.method == "POST" and response.url == endpoint(origin, agent, action)
        ) as saved:
            confirm(page)
        assert saved.value.status == 200
        resent = saved.value.request.post_data_json
        assert resent["review_id"] != first_identity
        assert resent["revision"] == initial["revision"] + 1
        # 依据证明未变化：指纹保持不变，只有核查修订前进。
        assert resent["history_epoch"] == initial["history_epoch"] and resent["fingerprint"] == initial["fingerprint"]
        expect(page.locator("#review-detail")).to_contain_text("独立核查结论：已核实未产生副作用")
        final = detail_of(page, origin, token, agent, action)
        assert final["resolved"] and len(final["history"]) == 2
    finally:
        context.close()


def test_unknown_submission_requires_explicit_recheck_then_replays_same_identity(review_server, ui_browser):
    origin, token, app = review_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agent = get(page, origin + "/api/v1/agents", token)["items"][0]["id"]
        turn = seed(page, app, agent, "ui-review-unknown")
        action = turn["action_id"]
        connect(page, origin)
        open_reviews(page)
        select_action(page, action)
        writes = []

        def fail(route):
            writes.append(route.request.post_data_json)
            route.fulfill(status=503, json={"error": "synthetic unavailable"})

        url = endpoint(origin, agent, action)
        page.route(url, fail)
        note(page, "owner evidence kept while unknown")
        page.locator("#review-submit").click()
        confirm(page)
        expect(page.locator("#review-status")).to_contain_text("登记结果尚未确认")
        expect(page.locator("#review-evidence")).to_be_disabled()
        expect(page.locator("#review-decision")).to_be_disabled()
        expect(page.locator("#review-submit")).to_be_disabled()
        expect(page.locator("#review-recheck")).to_be_visible()
        expect(page.locator("#review-replay")).to_be_hidden()
        page.locator("#review-form").dispatch_event("submit")
        assert len(writes) == 1
        held_identity = writes[0]["review_id"]
        page.unroute(url, fail)
        page.locator("#review-recheck").click()
        expect(page.locator("#review-detail")).to_contain_text("尚无独立人工核查结论")
        expect(page.locator("#review-status")).to_contain_text("可显式重放完全相同的登记请求")
        expect(page.locator("#review-replay")).to_be_visible()
        page.locator("#review-replay").click()
        with page.expect_response(
            lambda response: response.request.method == "POST" and response.url == endpoint(origin, agent, action)
        ) as replayed:
            confirm(page)
        assert replayed.value.status == 200
        assert replayed.value.request.post_data_json["review_id"] == held_identity
        expect(page.locator("#review-status")).to_contain_text("独立核查已登记")
        expect(page.locator("#review-detail")).to_contain_text("独立核查结论：已核实未产生副作用")
        final = detail_of(page, origin, token, agent, action)
        assert final["resolved"] and len(final["history"]) == 1
        # 重放前拦截器已移除：拦截到的只有第一次合成 503；重放直达服务端，
        # review_id 一致性已由上方回执 post_data_json 断言覆盖。
        assert len(writes) == 1 and writes[0]["review_id"] == held_identity

        # 追加场景：请求真实送达并已登记，但浏览器侧回执丢失——显式核对后
        # 确认已生效，不重放、不换标识重发。
        def lose_ack(route):
            writes.append(route.request.post_data_json)
            response = route.fetch()
            assert response.ok
            route.fulfill(status=503, json={"error": "synthetic lost acknowledgement"})

        page.route(url, lose_ack)
        note(page, "second submission whose acknowledgement is lost")
        page.locator("#review-submit").click()
        with page.expect_response(
            lambda response: response.request.method == "POST" and response.url == endpoint(origin, agent, action)
        ) as lost:
            confirm(page)
        assert lost.value.status == 503
        expect(page.locator("#review-status")).to_contain_text("登记结果尚未确认")
        lost_identity = writes[-1]["review_id"]
        page.unroute(url, lose_ack)
        page.locator("#review-recheck").click()
        expect(page.locator("#review-status")).to_contain_text("上次登记已确认生效")
        expect(page.locator("#review-detail")).to_contain_text("独立核查结论：已核实未产生副作用")
        assert detail_of(page, origin, token, agent, action)["last_review"]["evidence"].endswith(
            "acknowledgement is lost"
        )
        assert writes[-1]["review_id"] == lost_identity
    finally:
        context.close()


def test_late_receipt_in_another_agent_never_pollutes_the_current_scope(review_server, ui_browser):
    origin, token, app = review_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        first = get(page, origin + "/api/v1/agents", token)["items"][0]["id"]
        created = page.request.post(origin + "/api/v1/agents", headers=headers(token), data={"name": "second Agent"})
        assert created.ok
        second = created.json()["id"]
        old = seed(page, app, first, "ui-review-two-agents-old")
        newer = seed(page, app, second, "ui-review-two-agents-new")
        connect(page, origin)
        open_reviews(page)
        select_action(page, old["action_id"])
        # 只挂起第一次登记 POST；GET 详情/刷新放行，否则回切后详情读取会被挂住。
        held = []

        def hold_first_post(route):
            if route.request.method == "POST" and not held:
                held.append(route)
                return
            route.continue_()

        page.route(endpoint(origin, first, old["action_id"]), hold_first_post)
        note(page, "first agent owner evidence")
        page.locator("#review-submit").click()
        confirm(page)
        wait_for(page, lambda: held)
        # 切到第二个空间：提交占位随范围切换释放，草稿按「空间/动作」隔离。
        switch_agent(page, second)
        page.locator("#open-action-reviews").click()
        expect(page.locator("#work-title")).to_have_text("动作核查")
        select_action(page, newer["action_id"])
        note(page, "second agent current note")
        # 回原空间：挂起的登记仍以未确认状态恢复，草稿保留。
        switch_agent(page, first)
        page.locator("#open-action-reviews").click()
        select_action(page, old["action_id"])
        expect(page.locator("#review-status")).to_contain_text("登记结果尚未确认")
        expect(page.locator("#review-evidence")).to_have_value("first agent owner evidence")
        expect(page.locator("#review-submit")).to_be_disabled()
        expect(page.locator("#review-recheck")).to_be_visible()
        # 回第二个空间后释放迟到回执：不刷新当前对象，也不污染其草稿。
        switch_agent(page, second)
        page.locator("#open-action-reviews").click()
        select_action(page, newer["action_id"])
        expect(page.locator("#review-evidence")).to_have_value("second agent current note")
        held[0].continue_()
        wait_for(
            page,
            lambda: detail_of(page, origin, token, first, old["action_id"])["resolved"],
        )
        expect(page.locator("#review-detail")).to_contain_text(newer["action_id"])
        expect(page.locator("#review-evidence")).to_have_value("second agent current note")
        assert "first agent owner evidence" not in page.locator("#review-section").inner_text()
        # 回原空间：登记已生效的结论单独显示，原始 unknown 保持。
        switch_agent(page, first)
        page.locator("#open-action-reviews").click()
        select_action(page, old["action_id"])
        expect(page.locator("#review-detail")).to_contain_text("独立核查结论：已核实未产生副作用")
        expect(page.locator("#review-original-state")).to_have_text("unknown")
        # 上次草稿随登记成功消费：再次核查需重新填写依据后才可提交。
        expect(page.locator("#review-evidence")).to_have_value("")
        expect(page.locator("#review-submit")).to_be_disabled()
        note(page, "follow-up owner evidence")
        expect(page.locator("#review-submit")).to_be_enabled()
    finally:
        context.close()


def test_erased_evidence_body_never_returns_and_invalidates_old_conclusion(review_server, ui_browser):
    origin, token, app = review_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agent = get(page, origin + "/api/v1/agents", token)["items"][0]["id"]
        turn = seed(page, app, agent, "ui-review-erase")
        action = turn["action_id"]
        initial = detail_of(page, origin, token, agent, action)
        connect(page, origin)
        open_reviews(page)
        select_action(page, action)
        private = "owner-evidence-body-must-disappear-after-forgetting"
        note(page, private)
        page.locator("#review-submit").click()
        confirm(page)
        expect(page.locator("#review-status")).to_contain_text("独立核查已登记")
        expect(page.locator("#review-history")).to_contain_text(private)
        forgotten = context.request.delete(
            origin + f"/api/v1/agents/{agent}/messages/{turn['message_id']}", headers=headers(token)
        )
        assert forgotten.status == 200
        page.locator("#review-refresh-detail").click()
        expect(page.locator("#review-history")).to_contain_text("核查依据正文已清除或不可用")
        section = page.locator("#review-section")
        assert private not in section.inner_text()
        # 服务端合同：依据变化后 head 重置为 pending，当前修订下不再有有效结论；
        # 历史仍保留已清除正文的记录，旧结论不作为当前核查状态显示。
        expect(page.locator("#review-detail")).to_contain_text("尚无独立人工核查结论")
        conclusion = page.locator("#review-detail .review-conclusion")
        assert "已核实未产生副作用" not in conclusion.inner_text()
        current = detail_of(page, origin, token, agent, action)
        assert not current["review_valid"] and current["fingerprint"] != initial["fingerprint"]
        assert all(not row["evidence_available"] and "evidence" not in row for row in current["history"])
        assert section.get_by_role("button", name="重试", exact=True).count() == 0
    finally:
        context.close()


def test_list_and_history_pagination_with_two_actions(review_server, ui_browser):
    origin, token, app = review_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agent = get(page, origin + "/api/v1/agents", token)["items"][0]["id"]
        first = seed(page, app, agent, "ui-review-history-a")
        second = seed(page, app, agent, "ui-review-history-b")
        action = first["action_id"]

        # 服务端登记 21 条核查记录：详情首页 20 条，第二条通过「读取更多」到达。
        # 单事务桥接种子：走真实 commit 合同（内部自取当前修订），只占一个写事务，
        # 避免在常驻实例同机的环境下长时间高频写事务放大 readonly 抖动暴露。
        def seed_history(unit):
            for index in range(21):
                current = unit.action_review_get(agent, action)
                unit.action_review_commit(
                    agent,
                    action,
                    review_request(current, "not_applied", f"iteration {index} isolated check"),
                )
            return unit.action_review_get(agent, action)

        seeded = database_call(app, seed_history)
        assert seeded["revision"] == 21
        connect(page, origin)
        open_reviews(page)
        expect(page.locator("#review-list-status")).to_contain_text("已读到当前末尾")
        expect(page.locator("#review-more")).to_be_hidden()
        expect(page.locator("#review-select option")).to_have_count(3)
        select_action(page, action)
        expect(page.locator("#review-history article")).to_have_count(20)
        expect(page.locator("#review-more-history")).to_be_visible()
        page.locator("#review-more-history").click()
        expect(page.locator("#review-history article")).to_have_count(21)
        expect(page.locator("#review-more-history")).to_be_hidden()
        # 草稿按动作隔离：切换到另一个动作互不串写。
        note(page, "draft for the reviewed action")
        select_action(page, second["action_id"])
        expect(page.locator("#review-evidence")).to_have_value("")
        note(page, "draft for the second action")
        select_action(page, action)
        expect(page.locator("#review-evidence")).to_have_value("draft for the reviewed action")
    finally:
        context.close()


def test_ineligible_action_stays_read_only(review_server, ui_browser):
    origin, token, app = review_server
    context = ui_browser.new_context(viewport={"width": 1024, "height": 900})
    try:
        page = context.new_page()
        agent = get(page, origin + "/api/v1/agents", token)["items"][0]["id"]
        seed(page, app, agent, "ui-review-ineligible")
        connect(page, origin)
        open_reviews(page)
        action = page.locator("#review-select option").nth(1).get_attribute("value")
        select_action(page, action)

        def ineligible(route):
            real = route.fetch().json()
            route.fulfill(json={**real, "eligible": False, "protected_reasons": ["run_not_terminal"]})

        page.route(endpoint(origin, agent, action), ineligible)
        posts = []
        page.on(
            "request",
            lambda request: (
                posts.append(request)
                if request.method == "POST" and request.url == endpoint(origin, agent, action)
                else None
            ),
        )
        page.locator("#review-refresh-detail").click()
        expect(page.locator("#review-status")).to_contain_text("当前只读")
        expect(page.locator("#review-submit")).to_be_disabled()
        expect(page.locator("#review-evidence")).to_be_disabled()
        page.locator("#review-form").dispatch_event("submit")
        assert posts == []
    finally:
        context.close()
