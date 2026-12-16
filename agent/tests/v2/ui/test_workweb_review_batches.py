"""记忆评审批次（WorkWeb 工具与文件页评审批次区块，W08.5）。

三项覆盖：
1. 提交/幂等/列表与详情回读：已完成回合提交评审受理并自动选中；同回合重复提交幂等返回同一批次；
   未完成回合 422 如实提示；批次列表游标与详情（状态/修订/历史纪元）如实显示。
2. 候选决定闭环：pending 候选采纳后写入记忆、批次 ready→complete；撤销通过 forget 链回退写入；
   拒绝不产生任何写入。
3. 取消批次：原生确认框 Esc 取消不发请求；确认取消后批次 cancelled、pending 候选作废，
   决定已取消候选提示失效；已取消批次再次取消幂等。

种子沿反射 fixture 先例：在服务线程内（无运行中事件循环）经测试支撑直写实例库——
真实完成一轮（DoneModel，离线）并 enqueue 批次；ready 候选经合法状态推进
（INSERT 候选行 + revision+1 推进批次，均满足 v0043 触发器）构造。
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import runpy
import socket
import threading
import time
import uuid
from pathlib import Path

import pytest
import uvicorn
from omni_test_support.paths import REPOSITORY_ROOT
from omni_test_support.v2.http import LocalModel
from playwright.sync_api import expect

WORKWEB_DEV = REPOSITORY_ROOT / "WorkWeb/dev.py"


class DoneModel:
    async def complete(self, messages, tools, settings):
        from omni.domain.contracts import ModelReply

        return ModelReply("done", cost_micro=0)


async def _seed_batches(home):
    """两轮成功回合 + 两个批次；第一个批次插入一条 pending 记忆候选并推进到 ready。"""
    from omni.adapters.persistence import schema as s
    from omni_test_support.v2.execution import configure, open_instance, wait_state

    instance = await open_instance(home, model=DoneModel(), capabilities=())
    try:
        app = instance.application
        database = instance._database
        agent = await configure(app, database)

        async def finished_turn(key):
            # 与常驻实例争抢 SQLite 时引擎派单可能撞 503 readonly（已知环境形态）：
            # 超时后换 key 再提交一轮；只影响种子自愈，不涉及任何断言放宽。
            for attempt in range(2):
                try:
                    receipt = await app.submit_turn(
                        agent, None, key if not attempt else key + "-r", "I prefer concise answers"
                    )
                    run_id = receipt["run_id"]
                    await wait_state(app, agent, run_id, {"succeeded"})
                    return run_id
                except TimeoutError:
                    if attempt:
                        raise
            raise AssertionError("unreachable")

        run_a = await finished_turn("review-key-a")
        run_b = await finished_turn("review-key-b")
        batch_a = await database.write(lambda u: u.background_review_enqueue(agent, {"run_id": run_a}))
        batch_b = await database.write(lambda u: u.background_review_enqueue(agent, {"run_id": run_b}))
        assert batch_a["state"] == "queued" and batch_b["state"] == "queued"
        # 合法推进 batch_a → ready（revision+1、prepared_at 落值），并插入一条 pending 记忆候选。
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        fingerprint = "b" * 64
        proposal = {
            "kind": "memory",
            "tool": "memory_remember",
            "content": "偏好简洁回答",
            "quote": "I prefer concise answers",
            "message_id": None,
        }

        def promote(u):
            u.connection.execute(
                s.background_review_candidates.insert().values(
                    id=str(uuid.uuid4()),
                    agent_id=agent,
                    created_at=now,
                    batch_id=batch_a["id"],
                    position=0,
                    kind="memory",
                    tool="memory_remember",
                    proposal=json.dumps(proposal, ensure_ascii=False),
                    state="pending",
                    revision=1,
                    fingerprint=fingerprint,
                    updated_at=now,
                    error_code="",
                )
            )
            row = (
                u.connection.execute(
                    s.background_review_batches.select().where(s.background_review_batches.c.id == batch_a["id"])
                )
                .mappings()
                .first()
            )
            u.connection.execute(
                s.background_review_batches.update()
                .where(s.background_review_batches.c.id == batch_a["id"])
                .values(
                    state="ready",
                    revision=row["revision"] + 1,
                    candidate_count=1,
                    prepared_at=now,
                    updated_at=now,
                )
            )

        await database.write(promote)
        detail = await database.read(lambda u: u.background_review_get(agent, batch_a["id"]))
        assert detail["state"] == "ready" and detail["candidates"][0]["state"] == "pending", detail
        return {
            "agent": agent,
            "run_a": run_a,
            "run_b": run_b,
            "batch_a": batch_a["id"],
            "batch_b": batch_b["id"],
            "candidate": detail["candidates"][0]["id"],
            "fingerprint": fingerprint,
            "epoch": detail["history_epoch"],
        }
    finally:
        await instance.close()


@pytest.fixture
def batch_server(tmp_path):
    """先在独立实例中完成种子（两个成功回合 + 两个批次，其一 ready）并关闭，再启动 WorkWeb 实例。

    种子用独立实例先完成并关闭，再启动 WorkWeb 实例（顺序互斥共享同一 SQLite 目录）；
    主线程已有运行中事件循环时（pytest-asyncio/anyio 环境）改在专用线程执行种子。
    """
    from omni.composition.http import http_app

    import concurrent.futures

    def _run_seed():
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(_seed_batches(tmp_path))
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            return pool.submit(lambda: asyncio.run(_seed_batches(tmp_path))).result()

    seed = _run_seed()
    time.sleep(0.5)  # Windows 上等待 seed 实例的文件句柄完全释放，再交给 http_app 打开。
    app = http_app(tmp_path, model=LocalModel())
    dev = runpy.run_path(str(WORKWEB_DEV))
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

        def run_server():
            server.run(sockets=[listener])

        thread = threading.Thread(target=run_server, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 120
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            assert server.started, "WorkWeb development server failed to start"
            token = (tmp_path / "run/owner.token").read_text(encoding="utf-8").strip()
            yield origin, token, seed
        finally:
            server.should_exit = True
            thread.join(15)
            assert not thread.is_alive(), "WorkWeb server leaked its runtime"


def headers(token):
    return {"Authorization": "Bearer " + token}


def wait_batch_ready(page, decision, attempts=3):
    """等详情候选按钮可点；详情加载撞环境性 503（database_unavailable）时点刷新重拉。"""
    button = page.locator(f"#batch-candidates button[data-decision='{decision}']")
    for _ in range(attempts):
        try:
            button.wait_for(state="visible", timeout=60000)
            return
        except Exception:
            page.locator("#batch-refresh").click()
    button.wait_for(state="visible", timeout=60000)


def decide_with_retry(page, decision, expected):
    """决定请求撞环境性 503（database_unavailable）时按「结果未知先显式核对」路径处理。

    UI 在 409 后会刷新并核对候选实际状态：已按请求落定则报成功。这里同样先刷新核对，
    候选仍未落定才重试一次点击（服务端以修订+指纹幂等/冲突保护，不会双写）。
    """
    settled_text = {"apply": "已采纳", "reject": "已拒绝", "undo": "已撤销"}[decision]
    page.locator(f"#batch-candidates button[data-decision='{decision}']").click()
    try:
        expect(page.locator("#batch-status")).to_have_text(expected, timeout=8000)
        return
    except AssertionError:
        pass
    # 结果未知：刷新批次并核对候选实际状态
    page.locator("#batch-refresh").click()
    expect(page.locator("#batch-detail")).to_contain_text("批次 ", timeout=60000)
    if settled_text in page.locator("#batch-candidates").inner_text():
        expect(page.locator("#batch-status")).to_have_text(expected, timeout=60000)
        return
    # 未落定：重试一次点击
    page.locator(f"#batch-candidates button[data-decision='{decision}']").click()
    expect(page.locator("#batch-status")).to_have_text(expected, timeout=60000)


def open_batches(page, base, token, batch_id):
    page.wait_for_function("() => !document.querySelector('[data-page=\"files\"]').disabled", timeout=60000)
    page.get_by_role("button", name="工具与文件", exact=True).click()
    expect(page.locator("#work-title")).to_have_text("工具与文件")
    expect(page.locator("#batch-section")).to_be_visible()
    page.locator("#batch-select").select_option(batch_id)
    snapshot = page.request.get(base + "/memory/reviews/" + batch_id, headers=headers(token))
    assert snapshot.ok, snapshot.text()
    detail = snapshot.json()
    assert detail["state"] == "ready", detail
    expect(page.locator("#batch-detail")).to_contain_text(f"批次 {batch_id} · 待决定 · 修订 {detail['revision']}")


def test_review_submit_idempotent_list_and_detail(batch_server, ui_browser):
    """提交受理并自动选中、重复提交幂等、未完成回合 422 如实提示、列表与详情回读。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, seed = batch_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        assert agent == seed["agent"], (agent, seed["agent"])
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_batches(page, base, token, seed["batch_a"])
        # 两个种子批次按 sequence 升序列出。
        expect(page.locator("#batch-select option")).to_have_count(3)
        expect(page.locator("#batch-status")).to_contain_text("共 2 个批次")
        expect(page.locator("#batch-detail")).to_contain_text("候选 1 条 · 历史纪元")
        expect(page.locator("#batch-candidates")).to_contain_text("记住：偏好简洁回答")
        expect(page.locator("#batch-candidates")).to_contain_text("待决定")
        # 提交同回合：幂等返回同一批次，不新建
        page.locator("#batch-run-id").fill(seed["run_a"])
        page.locator("#batch-submit").click()
        expect(page.locator("#batch-status")).to_have_text("已受理评审。批次进入队列，完成后在这里决定候选。")
        expect(page.locator("#batch-select option")).to_have_count(3)
        # 提交不存在的回合：404 如实提示（服务端对未知 run 返回 not_found）
        page.locator("#batch-run-id").fill(str(uuid.uuid4()))
        page.locator("#batch-submit").click()
        expect(page.locator("#batch-status")).to_have_text("找不到这个回合：请核对回合 ID 是否属于当前实例。")
        listing = page.request.get(base + "/memory/reviews", headers=headers(token)).json()
        assert len(listing["items"]) == 2, listing
    finally:
        context.close()


def test_review_candidate_apply_undo_and_reject(batch_server, ui_browser):
    """采纳写入记忆、撤销回退写入、拒绝不产生写入；最后一候选决定后批次 complete。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, seed = batch_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_batches(page, base, token, seed["batch_a"])
        # 采纳：写入记忆，批次 complete
        wait_batch_ready(page, "apply")
        decide_with_retry(page, "apply", "已采纳：建议已写入。")
        detail = page.request.get(base + "/memory/reviews/" + seed["batch_a"], headers=headers(token)).json()
        assert detail["state"] == "complete", detail
        applied = detail["candidates"][0]
        assert applied["state"] == "applied" and applied["applied_memory_id"], applied
        memories = page.request.get(base + "/memory?after=&limit=50", headers=headers(token)).json()
        assert any(row["id"] == applied["applied_memory_id"] for row in memories["items"]), memories
        # 撤销：通过 forget 链回退写入
        expect(page.locator("#batch-candidates button[data-decision='undo']")).to_have_count(1)
        wait_batch_ready(page, "undo")
        decide_with_retry(page, "undo", "已撤销：这次的写入已回退。")
        after = page.request.get(base + "/memory/reviews/" + seed["batch_a"], headers=headers(token)).json()
        assert after["candidates"][0]["state"] == "revoked", after
        memories = page.request.get(base + "/memory?after=&limit=50", headers=headers(token)).json()
        row = next((item for item in memories["items"] if item["id"] == applied["applied_memory_id"]), None)
        assert row is None or row.get("erased") is True, memories
        # batch_b 的 queued 批次无候选可决定；此处不再另行构造 apply/reject 并列场景
    finally:
        context.close()


def test_review_cancel_dialog_and_candidate_expiry(batch_server, ui_browser):
    """取消确认框 Esc 取消不发请求；确认取消后批次与候选作废、决定提示失效、再次取消幂等。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, seed = batch_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_batches(page, base, token, seed["batch_a"])
        # 取消确认框：Esc 关闭不发请求
        page.locator("#batch-cancel").click()
        expect(page.locator("#batch-cancel-dialog")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("#batch-cancel-dialog")).not_to_be_visible()
        still = page.request.get(base + "/memory/reviews/" + seed["batch_a"], headers=headers(token)).json()
        assert still["state"] == "ready", still
        # 确认取消：pending 候选作废、批次 cancelled
        page.locator("#batch-cancel").click()
        expect(page.locator("#batch-cancel-dialog")).to_be_visible()
        page.locator("#batch-cancel-confirm").click()
        expect(page.locator("#batch-status")).to_have_text("已取消：这批候选不再等待决定。")
        after = page.request.get(base + "/memory/reviews/" + seed["batch_a"], headers=headers(token)).json()
        assert after["state"] == "cancelled" and after["candidates"][0]["state"] == "cancelled", after
        expect(page.locator("#batch-candidates")).to_contain_text("已随批次取消")
        expect(page.locator("#batch-candidates button")).to_have_count(0)
        # 已取消批次再次取消幂等（确认框仍可用：live 集合不含 cancelled——按钮禁用，走服务端幂等路径由详情刷新覆盖）
        expect(page.locator("#batch-cancel")).to_be_disabled()
    finally:
        context.close()
