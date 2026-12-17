"""Managed job public detail and idempotent cancellation from the Ticket history page."""

from __future__ import annotations

import time

import pytest
from playwright.sync_api import expect
from test_workweb_ui import _serve_workweb, _worker_goal, configure_fixture_model

from omni.domain.contracts import Invocation, ModelReply

JOB_REQUEST = {
    "key": "assemble-1",
    "tool": "files_write",
    "arguments": {"path": "job.txt", "content": "job output"},
    "deadline_seconds": 120,
}


class JobDispatchModel:
    """Plan one jobs-enabled task; the worker submits one managed job and stalls on approval."""

    async def complete(self, messages, tools, settings):
        if _worker_goal(messages):
            if messages[-1]["role"] == "tool":
                return ModelReply("Job submitted; ending at a safe boundary", cost_micro=0)
            return ModelReply("Submit", (Invocation("job", "owa_job_start", dict(JOB_REQUEST)),), cost_micro=0)
        if "owa_plan" in {tool.name for tool in tools}:
            if any(message["role"] == "tool" for message in messages):
                return ModelReply("Plan queued", cost_micro=0)
            return ModelReply(
                "Plan",
                (
                    Invocation(
                        "plan",
                        "owa_plan",
                        {
                            "tasks": [
                                {
                                    "key": "build",
                                    "goal": "submit job",
                                    "profile": "coding",
                                    "tools": ["files_write"],
                                    "max_calls": 4,
                                    "jobs": True,
                                },
                            ]
                        },
                    ),
                ),
                cost_micro=0,
                completion_reason="tool_calls",
            )
        return ModelReply("好的。", cost_micro=0)


@pytest.fixture
def job_server(tmp_path):
    with _serve_workweb(tmp_path, JobDispatchModel(), omniweave_mode="dispatch") as value:
        yield (*value, tmp_path)


def headers(token):
    return {"Authorization": "Bearer " + token}


def connect(page, origin):
    page.goto(origin + "/workweb/")
    expect(page.locator("#connection-status")).to_have_text("已连接实例")


def open_history(page):
    page.locator("#open-directory").click()
    page.locator('[data-feature="chat.omniweave_ticket_options"]').click()
    page.locator(".directory-destination button").click()
    expect(page.locator("#work-title")).to_have_text("Ticket 历史")


def switch_agent(page, agent):
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#agent-select").select_option(agent)
    expect(page.locator("#connection-error")).to_contain_text("正在切换")
    expect(page.locator("#connection-error")).to_have_text("")
    page.locator("#close-settings").click()


def seed_job(page, origin, token, agent_id):
    """Bind the main conversation, dispatch one turn and wait for the running job identity."""
    base = origin + "/api/v1/agents/" + agent_id
    binding = page.request.put(base + "/omniweave/main-session", headers=headers(token), data={"session_id": None})
    assert binding.ok, binding.text()
    session_id = binding.json()["session_id"]
    turn = page.request.post(
        base + "/turns",
        headers=headers(token),
        data={"key": "job-ui", "session_id": session_id, "message": "Run a managed job"},
    )
    assert turn.status == 202, turn.text()
    receipt = turn.json()
    query = base + "/omniweave/sessions/" + session_id + "/tickets?run_id=" + receipt["run_id"]
    deadline = time.monotonic() + 120
    view = None
    while time.monotonic() < deadline:
        response = page.request.get(query, headers=headers(token))
        if response.ok:
            view = response.json()
            job = view["tasks"][0].get("job") if view.get("tasks") else None
            if job and job.get("job_id") and job.get("state") in {"running", "queued"}:
                return session_id, receipt, view["tasks"][0]
        page.wait_for_timeout(50)
    raise AssertionError(view)


def job_view(page, origin, token, agent_id, job_id):
    response = page.request.get(
        origin + "/api/v1/agents/" + agent_id + "/omniweave/jobs/" + job_id, headers=headers(token)
    )
    assert response.ok, response.text()
    return response.json()


def test_job_detail_and_cancel_close_loop(job_server, ui_browser):
    origin, token = job_server[:2]
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        session_id, receipt, task = seed_job(page, origin, token, agent)
        job_id = task["job"]["job_id"]
        assert task["state"] == "waiting_external"
        deadline = time.monotonic() + 120
        running = job_view(page, origin, token, agent, job_id)
        while running["state"] != "running" and time.monotonic() < deadline:
            page.wait_for_timeout(100)
            running = job_view(page, origin, token, agent, job_id)
        assert running["state"] == "running", running
        connect(page, origin)
        open_history(page)
        # 历史页按记忆的选择重新载入同一目标；等待公开详情出现作业块。
        expect(page.locator("#ticket-tasks")).to_contain_text("外部作业", timeout=60000)
        first_task = page.locator("#ticket-tasks > li").first
        expect(first_task.locator(".ticket-state")).to_have_text("等待外部作业")
        cancel = first_task.locator("button", has_text="请求取消")
        expect(cancel).to_be_enabled()

        detail_button = first_task.locator("button", has_text="作业详情")
        detail_button.click()
        job_detail = first_task.locator(".ticket-job-detail")
        expect(job_detail.locator(".ticket-metadata")).to_contain_text("正在执行")
        expect(job_detail).to_contain_text("files_write")
        expect(job_detail).to_contain_text("v1（当前 v1）")
        expect(job_detail.locator(".ticket-warning")).to_have_count(0)

        cancel.click()
        expect(page.locator("#ticket-status")).to_contain_text("已登记取消请求")
        expect(first_task).to_contain_text("已请求取消")
        expect(cancel).to_be_disabled()

        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            view = job_view(page, origin, token, agent, job_id)
            if view["state"] == "cancelled":
                break
            page.wait_for_timeout(100)
        assert view["state"] == "cancelled", view
        assert view["cancel_requested"] is True

        # 刷新后重新载入同一目标：取消后的回执与终态阶段只读，不再提供取消入口。
        page.locator("#ticket-refresh").click()
        expect(page.locator("#ticket-tasks")).to_contain_text("外部作业", timeout=60000)
        refreshed = page.locator("#ticket-tasks > li").first
        expect(refreshed.locator("button", has_text="请求取消")).to_be_disabled()
        refreshed.locator("button", has_text="作业详情").click()
        expect(refreshed.locator(".ticket-job-detail .ticket-metadata")).to_contain_text("已取消")
        expect(refreshed.locator(".ticket-job-detail")).to_contain_text("owa_job_cancelled")
        expect(refreshed.locator(".ticket-job-detail")).to_contain_text("服务端已登记")
        expect(refreshed.locator(".ticket-job-detail .ticket-warning")).to_have_count(0)
        assert session_id and receipt["run_id"]
    finally:
        context.close()


def test_unknown_job_action_requires_review_before_any_replay(job_server, ui_browser):
    origin, token, home = job_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        _session_id, _receipt, task = seed_job(page, origin, token, agent)
        job_id = task["job"]["job_id"]
        # 等作业进入执行并登记外写动作，再注入结果未知。
        deadline = time.monotonic() + 180
        view = job_view(page, origin, token, agent, job_id)
        while time.monotonic() < deadline and (view["state"] != "running" or not view["action_id"]):
            page.wait_for_timeout(100)
            view = job_view(page, origin, token, agent, job_id)
        assert view["state"] == "running" and view["action_id"], view
        # 桥接注入：作业的外写动作结果未知 → 公开阶段必须显示待核查。
        from omni.adapters.persistence.sqlalchemy_access import database_engine

        engine = database_engine(home / "data/omni.db")
        try:
            with engine.connect() as connection:
                connection.info["omni_write"] = True
                with connection.begin():
                    changed = connection.exec_driver_sql(
                        "UPDATE actions SET state='unknown' WHERE id=?", (view["action_id"],)
                    ).rowcount
        finally:
            engine.dispose()
        assert changed == 1, view
        view = job_view(page, origin, token, agent, job_id)
        assert view["phase"] == "needs_review", view
        connect(page, origin)
        open_history(page)
        expect(page.locator("#ticket-tasks")).to_contain_text("外部作业", timeout=60000)
        first_task = page.locator("#ticket-tasks > li").first
        first_task.locator("button", has_text="作业详情").click()
        detail = first_task.locator(".ticket-job-detail")
        expect(detail.locator(".ticket-metadata")).to_contain_text("待核查")
        expect(detail.locator(".ticket-warning")).to_contain_text("作业写入结果未知")
        expect(detail.locator(".ticket-warning")).to_contain_text("不会重放或改写该作业")
    finally:
        context.close()


def test_late_job_receipt_in_another_agent_never_pollutes_current_view(job_server, ui_browser):
    origin, token = job_server[:2]
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        first = agents[0]["id"]
        created = page.request.post(origin + "/api/v1/agents", headers=headers(token), data={"name": "second Agent"})
        assert created.status in (200, 201), created.text()
        second = created.json()["id"]
        _session_id, _receipt, task = seed_job(page, origin, token, first)
        job_id = task["job"]["job_id"]
        connect(page, origin)
        open_history(page)
        expect(page.locator("#ticket-tasks")).to_contain_text("外部作业", timeout=60000)
        first_task = page.locator("#ticket-tasks > li").first
        # 挂起作业详情请求，再切换空间；迟到回执不得渲染进新空间的详情区。
        held = []
        job_url = origin + "/api/v1/agents/" + first + "/omniweave/jobs/" + job_id
        page.route(job_url, lambda route: held.append(route), times=1)
        first_task.locator("button", has_text="作业详情").click()
        expect(page.locator("#ticket-detail")).to_contain_text("正在读取作业详情")
        switch_agent(page, second)
        page.locator("#open-ticket-history").click()
        expect(page.locator("#ticket-status")).to_contain_text("先选择或建立一段会话")
        expect(page.locator("#ticket-detail")).not_to_contain_text("作业编号")
        held[0].continue_()
        page.wait_for_timeout(500)
        expect(page.locator("#ticket-detail")).not_to_contain_text("作业编号")
        # 回到原空间重新读取：详情正常，且绑定的是本空间作业。
        switch_agent(page, first)
        page.locator("#open-ticket-history").click()
        expect(page.locator("#work-title")).to_have_text("Ticket 历史")
        expect(page.locator("#ticket-tasks")).to_contain_text("外部作业", timeout=60000)
        restored = page.locator("#ticket-tasks > li").first
        restored.locator("button", has_text="作业详情").click()
        expect(restored.locator(".ticket-job-detail .ticket-metadata")).to_contain_text("正在执行")
        expect(restored.locator(".ticket-job-detail")).to_contain_text(job_id)
    finally:
        context.close()
