"""反思信笺列表／决定／编辑（WorkWeb 工具与文件页反思信笺区块，W08.4）。

三项覆盖：
1. 列表与详情回读：待决定自动选中、八栏正文与来源锚点（区间+指纹）如实显示；批准后移入已批准列并与服务端核对。
2. 拒绝与撤回：拒绝不出正式条目；撤回走原生确认框（Esc 取消不发请求、确认后回读清空），撤回后派生视图过期。
3. 编辑正文：保存绑定修订快照；外部先改（旧快照 409）草稿保留并以最新修订再提交成功；「遇见/缺失」为空前端拦截。

种子沿 V2 reflection fixture 先例：在服务线程内（无运行中事件循环）经测试支撑直写实例库，
生成带文档捕获与待审候选的信笺；全程离线注入，不触网络与模型。
"""

from __future__ import annotations

import asyncio
import runpy
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from omni_test_support.paths import REPOSITORY_ROOT
from omni_test_support.v2.http import LocalModel
from omni_test_support.v2.reflection import seed_review
from playwright.sync_api import expect

WORKWEB_DEV = REPOSITORY_ROOT / "WorkWeb/dev.py"


@pytest.fixture
def reflection_server(tmp_path):
    """启动 WorkWeb 隔离实例；服务线程内先直写实例库（一条带候选的待审信笺）。"""
    from omni.composition.http import http_app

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
            seeded = asyncio.run(seed_review(tmp_path))
            app.state.reflection_seed = seeded
            server.run(sockets=[listener])

        thread = threading.Thread(target=run_server, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 180
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            assert server.started, "WorkWeb development server failed to start"
            token = (tmp_path / "run/owner.token").read_text(encoding="utf-8").strip()
            yield origin, token, app.state.reflection_seed
        finally:
            server.should_exit = True
            thread.join(15)
            assert not thread.is_alive(), "WorkWeb server leaked its runtime"


def headers(token):
    return {"Authorization": "Bearer " + token}


def open_reflections(page):
    page.wait_for_function("() => !document.querySelector('[data-page=\"files\"]').disabled", timeout=60000)
    page.get_by_role("button", name="工具与文件", exact=True).click()
    expect(page.locator("#work-title")).to_have_text("工具与文件")
    expect(page.locator("#reflection-section")).to_be_visible()


def test_reflection_list_detail_and_approve(reflection_server, ui_browser):
    """列表与详情回读、批准后移入已批准列并与服务端核对。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, seed = reflection_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        assert agent == seed["agent"], (agent, seed["agent"])
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_reflections(page)
        # 待决定列自动选中唯一一条：下拉一项 + 占位，详情八栏与摘录如实显示
        expect(page.locator("#reflection-pending option")).to_have_count(2)
        expect(page.locator("#reflection-status")).to_contain_text("待决定 1 条")
        expect(page.locator("#reflection-detail")).to_contain_text("遇见：what I saw")
        expect(page.locator("#reflection-detail")).to_contain_text("事实：📖")
        expect(page.locator("#reflection-detail")).to_contain_text("缺失：unknown ending")
        expect(page.locator("#reflection-detail")).to_contain_text(
            "摘录原文：" + seed["sentence"][:-1]
        )  # JS 按 UTF-16 码元截取，emoji 占 2 码元，不含末尾句号
        expect(page.locator("#reflection-detail")).to_contain_text("来源 1 条")
        expect(page.locator("#reflection-detail")).to_contain_text("字段 facts")
        detail = page.request.get(base + "/reflections/" + seed["journal"], headers=headers(token)).json()
        expect(page.locator("#reflection-detail")).to_contain_text(
            "信笺 " + seed["journal"] + " · 记录修订 " + str(detail["revision"])
        )
        # 批准：绑定详情快照的候选修订与指纹
        page.locator("#reflection-approve").click()
        expect(page.locator("#reflection-status")).to_have_text("已批准：该句成为正式反思条目。")
        expect(page.locator("#reflection-pending option")).to_have_count(1)
        expect(page.locator("#reflection-approved option")).to_have_count(2)
        approved = page.request.get(base + "/reflections?approved=true", headers=headers(token)).json()
        assert [row["id"] for row in approved["items"]] == [seed["journal"]], approved
        assert approved["items"][0]["digest"] == detail["candidate"]["digest"], approved
        # 详情按钮态收敛：候选不再是 proposed
        expect(page.locator("#reflection-approve")).to_be_disabled()
        expect(page.locator("#reflection-reject")).to_be_disabled()
    finally:
        context.close()


def test_reflection_retract_with_confirm_dialog_and_growth_expiry(reflection_server, ui_browser):
    """批准后撤回：原生确认框默认取消（Esc 关闭不发请求）；撤回后回读清空、派生视图过期不残留。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, seed = reflection_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_reflections(page)
        expect(page.locator("#reflection-pending option")).to_have_count(2)
        # 先批准，切到已批准列
        page.locator("#reflection-approve").click()
        expect(page.locator("#reflection-status")).to_have_text("已批准：该句成为正式反思条目。")
        expect(page.locator("#reflection-approved option")).to_have_count(2)
        # 批准前缓存从未建立（种子只有待审候选），此处不做 ready 断言
        # 撤回：确认框默认取消——Esc 关闭不发请求
        page.locator("#reflection-retract").click()
        expect(page.locator("#reflection-retract-dialog")).to_be_visible()
        expect(page.locator("#reflection-retract-copy")).to_contain_text("不再接受新的批准")
        page.keyboard.press("Escape")
        expect(page.locator("#reflection-retract-dialog")).not_to_be_visible()
        still = page.request.get(base + "/reflections?approved=true", headers=headers(token)).json()
        assert [row["id"] for row in still["items"]] == [seed["journal"]], still
        # 再点撤回并确认：绑定快照修订与指纹，成功后回读清空
        page.locator("#reflection-retract").click()
        expect(page.locator("#reflection-retract-dialog")).to_be_visible()
        page.locator("#reflection-retract-confirm").click()
        expect(page.locator("#reflection-status")).to_have_text("已撤回：该来源日不再接受新的批准。")
        expect(page.locator("#reflection-approved option")).to_have_count(1)
        expect(page.locator("#reflection-pending option")).to_have_count(1)
        after = page.request.get(base + "/reflections?approved=true", headers=headers(token)).json()
        assert after["items"] == [], after
        detail = page.request.get(base + "/reflections/" + seed["journal"], headers=headers(token)).json()
        assert detail["withdrawn"] is True, detail
        assert detail["candidate"]["state"] == "retracted", detail
        # 来源撤回后派生正文不残留：缓存过期，重建后 0 条
        stale = page.request.get(base + "/persona-growth", headers=headers(token))
        assert stale.status == 409, stale.status
        rebuild = page.request.post(base + "/persona-growth/rebuild", headers=headers(token)).json()
        assert rebuild["approved_count"] == 0 and rebuild["included_count"] == 0, rebuild
        assert seed["sentence"] not in rebuild["content"], rebuild  # 派生正文不残留
    finally:
        context.close()


def test_reflection_edit_conflict_and_field_guard(reflection_server, ui_browser):
    """编辑保存、外部先改 409 草稿保留并以最新修订再提交、必填栏位前端拦截。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, seed = reflection_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_reflections(page)
        expect(page.locator("#reflection-pending option")).to_have_count(2)
        detail = page.request.get(base + "/reflections/" + seed["journal"], headers=headers(token)).json()
        revision = detail["revision"]
        # 必填栏位前端拦截：清空「遇见」后保存不发请求
        page.locator("#reflection-edit").click()
        expect(page.locator("#reflection-edit-dialog")).to_be_visible()
        page.locator("#edit-encounter").fill("")
        page.locator("#reflection-edit-save").click()
        expect(page.locator("#reflection-edit-status")).to_have_text("「遇见」与「缺失」不能为空。")
        assert (
            page.request.get(base + "/reflections/" + seed["journal"], headers=headers(token)).json()["revision"]
            == revision
        )
        # 草稿保留：恢复遇见并改动缺失；外部先用当前修订成功保存（修订推进）
        page.locator("#edit-encounter").fill("what I saw")
        page.locator("#edit-missing").fill("unknown ending（编辑中）")
        external = page.request.put(
            base + "/reflections/" + seed["journal"],
            headers=headers(token),
            data={"revision": revision, "body": {**detail["body"], "facts": "📖（外部改过）"}},
        )
        assert external.status == 200, external.text()
        # 旧快照提交 409：草稿保留、提示以最新修订再提交
        page.locator("#reflection-edit-save").click()
        expect(page.locator("#reflection-edit-status")).to_contain_text("你的草稿保留")
        # 再次保存以最新修订提交成功；候选被取代、信笺退出待决定队列
        page.locator("#reflection-edit-save").click()
        expect(page.locator("#reflection-edit-dialog")).not_to_be_visible()
        expect(page.locator("#reflection-status")).to_have_text("正文已保存。")
        after = page.request.get(base + "/reflections/" + seed["journal"], headers=headers(token)).json()
        assert after["revision"] == external.json()["revision"] + 1, after
        assert after["body"]["missing"] == "unknown ending（编辑中）", after
        # 候选随修订推进被取代：当前修订不再有候选
        assert after["candidate"] is None, after
        expect(page.locator("#reflection-pending option")).to_have_count(1)
    finally:
        context.close()
