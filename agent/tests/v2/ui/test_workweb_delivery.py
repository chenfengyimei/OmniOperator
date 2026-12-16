"""Ticket 页交付阶段记账：受理、Worker 发布与最终交付分别以服务端回执为准。"""

from __future__ import annotations

import json
import time

import pytest
from playwright.sync_api import expect
from test_workweb_jobs import JobDispatchModel, connect, headers, open_history, seed_job
from test_workweb_ui import DispatchArtifactModel, _serve_workweb, _worker_goal, configure_fixture_model

from omni.domain.contracts import Invocation, ModelReply


class DeliveredModel(DispatchArtifactModel):
    """核验任务真实读取已发布产物，最终交付按实际阶段记为 completed。"""

    def __init__(self):
        self.artifact_id = ""

    async def complete(self, messages, tools, settings):
        goal = _worker_goal(messages)
        last = messages[-1]
        if goal == "write report" and last["role"] == "tool":
            self.artifact_id = str(json.loads(last["content"])["artifact_id"])
        if goal == "review report" and not [message for message in messages if message["role"] == "tool"]:
            if not self.artifact_id:
                return ModelReply("Worker prompt is missing the published artifact", cost_micro=0)
            return ModelReply(
                "Verify",
                (Invocation("read", "read_shared", {"artifact_id": self.artifact_id}),),
                cost_micro=0,
                completion_reason="tool_calls",
            )
        return await super().complete(messages, tools, settings)


def bind(page, base, token):
    response = page.request.put(base + "/omniweave/main-session", headers=headers(token), data={"session_id": None})
    assert response.ok, response.text()
    return response.json()["session_id"]


def wait_delivery(page, base, token, session, run_id, outcome=None, timeout=120):
    """轮询公开 Ticket 投影，直到最终交付登记（或等待外部阶段出现）。"""
    query = base + f"/omniweave/sessions/{session}/tickets?run_id=" + run_id
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        response = page.request.get(query, headers=headers(token))
        if response.ok:
            last = response.json()
            delivery = last.get("delivery")
            if delivery and delivery.get("outcome") and (outcome is None or delivery["outcome"] == outcome):
                return last
        page.wait_for_timeout(50)
    raise AssertionError(last)


@pytest.fixture
def delivered_server(tmp_path):
    with _serve_workweb(tmp_path, DeliveredModel(), omniweave_mode="dispatch") as value:
        yield value


@pytest.fixture
def unverified_server(tmp_path):
    # 核验任务被授予产物但从未读取：任务成功、核验未通过 → 交付按实际阶段记为 partial。
    with _serve_workweb(tmp_path, DispatchArtifactModel(), omniweave_mode="dispatch") as value:
        yield value


@pytest.fixture
def job_server(tmp_path):
    with _serve_workweb(tmp_path, JobDispatchModel(), omniweave_mode="dispatch") as value:
        yield (*value, tmp_path)


def test_completed_delivery_shows_three_separate_stage_receipts(delivered_server, ui_browser):
    origin, token = delivered_server[:2]
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        session = bind(page, base, token)
        turn = page.request.post(
            base + "/turns",
            headers=headers(token),
            data={"key": "delivery-ui", "session_id": session, "message": "整理明天的安排"},
        )
        assert turn.status == 202, turn.text()
        view = wait_delivery(page, base, token, session, turn.json()["run_id"], outcome="completed")
        assert view["delivery"]["outcome"] == "completed", view["delivery"]
        connect(page, origin)
        open_history(page)
        stages = page.locator("#ticket-delivery-stages")
        expect(stages).to_be_visible()
        # 受理、Worker 发布与最终交付各自一行，各以服务端回执为准。
        expect(page.locator("#ticket-stage-accepted")).to_have_text("已受理（计划已提交）")
        publish = page.locator("#ticket-stage-publish")
        expect(publish).to_contain_text("共 2 项")
        expect(publish).to_contain_text("已完成 2")
        expect(page.locator("#ticket-stage-delivery")).to_have_text("已完成交付")
        # 已完成交付不再显示等待或部分交付警告。
        expect(page.locator("#ticket-detail")).not_to_contain_text("尚未登记最终交付")
        expect(page.locator("#ticket-detail")).not_to_contain_text("不把部分交付记为完成")
    finally:
        context.close()


def test_partial_delivery_is_never_displayed_as_completed(unverified_server, ui_browser):
    origin, token = unverified_server[:2]
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        session = bind(page, base, token)
        turn = page.request.post(
            base + "/turns",
            headers=headers(token),
            data={"key": "partial-ui", "session_id": session, "message": "整理并核对一份安排"},
        )
        assert turn.status == 202, turn.text()
        view = wait_delivery(page, base, token, session, turn.json()["run_id"], outcome="partial")
        assert view["delivery"]["outcome"] == "partial", view["delivery"]
        connect(page, origin)
        open_history(page)
        expect(page.locator("#ticket-stage-accepted")).to_have_text("已受理（计划已提交）")
        expect(page.locator("#ticket-stage-delivery")).to_have_text("部分交付")
        # 部分交付必须与完成分开显示，并说明核验未通过。
        expect(page.locator("#ticket-detail .ticket-warning", has_text="部分任务未通过核验")).to_be_visible()
        expect(page.locator("#ticket-detail")).to_contain_text("不把部分交付记为完成")
        expect(page.locator("#ticket-stage-delivery")).not_to_contain_text("已完成交付")
    finally:
        context.close()


def test_unfinished_delivery_and_external_job_are_accounted_separately(job_server, ui_browser):
    origin, token = job_server[:2]
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        _session_id, _receipt, task = seed_job(page, origin, token, agent)
        assert task["state"] == "waiting_external", task
        connect(page, origin)
        open_history(page)
        expect(page.locator("#ticket-tasks")).to_contain_text("外部作业", timeout=60000)
        expect(page.locator("#ticket-stage-accepted")).to_have_text("已受理（计划已提交）")
        publish = page.locator("#ticket-stage-publish")
        expect(publish).to_contain_text("共 1 项")
        expect(publish).to_contain_text("进行或等待 1")
        expect(publish).to_contain_text("外部作业回执与最终交付分别记账")
        expect(page.locator("#ticket-stage-delivery")).to_have_text("尚未登记最终交付")
        expect(page.locator("#ticket-detail")).to_contain_text("任务完成或外部作业回执不等于最终交付完成")
    finally:
        context.close()
