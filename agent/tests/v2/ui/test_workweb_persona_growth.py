"""人格成长派生视图与显式重建（WorkWeb 工具与文件页人格成长区块，W08.3）。

两项覆盖：
1. 就绪读取：正文、元信息（已批准/视图条数、构建时间、指纹）与刷新回读一致；显式重建幂等回读。
2. 来源撤回后缓存过期（GET 409 persona_growth_stale）：旧正文不残留，重建后以当前台账渲染并回读一致。

种子沿 V2 persona fixture 先例：在服务线程内（无运行中事件循环）经测试支撑直写实例库，
批准一条反思并构建缓存；撤回用既有 POST /reflections/candidates/{id}/decision 路由作为外部
变化驱动（UI 接线在 W08.4）。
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
from omni_test_support.v2.reflection import seed_persona
from playwright.sync_api import expect

WORKWEB_DEV = REPOSITORY_ROOT / "WorkWeb/dev.py"


@pytest.fixture
def growth_server(tmp_path):
    """启动 WorkWeb 隔离实例；服务线程内先直写实例库（批准一条反思并构建缓存）。"""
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
            seeded = asyncio.run(seed_persona(tmp_path))
            app.state.persona_seed = seeded
            server.run(sockets=[listener])

        thread = threading.Thread(target=run_server, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 180
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            assert server.started, "WorkWeb development server failed to start"
            token = (tmp_path / "run/owner.token").read_text(encoding="utf-8").strip()
            yield origin, token, app.state.persona_seed
        finally:
            server.should_exit = True
            thread.join(15)
            assert not thread.is_alive(), "WorkWeb server leaked its runtime"


def headers(token):
    return {"Authorization": "Bearer " + token}


def open_persona(page):
    page.wait_for_function("() => !document.querySelector('[data-page=\"files\"]').disabled", timeout=60000)
    page.get_by_role("button", name="工具与文件", exact=True).click()
    expect(page.locator("#work-title")).to_have_text("工具与文件")
    expect(page.locator("#growth-section")).to_be_visible()


def test_persona_growth_read_stale_and_rebuild(growth_server, ui_browser):
    """就绪回读、撤回后 409 过期不残留旧正文、显式重建后回读一致。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, seed = growth_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        assert agent == seed["agent"], (agent, seed["agent"])
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_persona(page)
        # 就绪：正文与元信息如实回读
        expect(page.locator("#growth-detail")).to_contain_text(seed["sentence"])
        expect(page.locator("#growth-detail")).to_contain_text("已批准 1 条")
        expect(page.locator("#growth-detail")).to_contain_text("构建于 ")
        ready = page.request.get(base + "/persona-growth", headers=headers(token)).json()
        expect(page.locator("#growth-detail")).to_contain_text(ready["sha256"][:16])
        assert ready["state"] == "ready" and ready["approved_count"] == 1, ready
        # 显式重建（幂等）：回执与服务端一致
        page.locator("#growth-rebuild").click()
        expect(page.locator("#growth-status")).to_contain_text("已按当前已批准反思重建")
        rebuilt = page.request.get(base + "/persona-growth", headers=headers(token)).json()
        assert rebuilt["sha256"] == ready["sha256"], rebuilt
        # 来源撤回（外部用既有 decision 路由）：缓存过期 → 409，旧正文不残留
        retract = page.request.post(
            base + "/reflections/candidates/" + seed["candidate"] + "/decision",
            headers=headers(token),
            data={"decision": "retract", "revision": seed["revision"], "digest": seed["digest"]},
        )
        assert retract.status == 200, retract.text()
        page.locator("#growth-refresh").click()
        expect(page.locator("#growth-status")).to_contain_text("派生视图已过期")
        expect(page.locator("#growth-detail")).not_to_contain_text(seed["sentence"])
        expect(page.locator("#growth-detail")).not_to_contain_text("已批准 1 条")
        stale = page.request.get(base + "/persona-growth", headers=headers(token))
        assert stale.status == 409, stale.status
        # 重建后以当前台账渲染：0 条已批准，空视图如实显示
        page.locator("#growth-rebuild").click()
        expect(page.locator("#growth-status")).to_contain_text("已按当前已批准反思重建")
        expect(page.locator("#growth-detail")).to_contain_text("已批准 0 条")
        expect(page.locator("#growth-detail")).not_to_contain_text(seed["sentence"])
        after = page.request.get(base + "/persona-growth", headers=headers(token)).json()
        assert after["approved_count"] == 0 and after["included_count"] == 0, after
        assert after["sha256"] != ready["sha256"], after
    finally:
        context.close()
