"""实例对象列表、详情、固定与下载（WorkWeb 工具与文件页「对象」区块，W11.1）。

两项覆盖：
1. 列表/详情/固定闭环：API 上传 → 列表卡片（类型/固定徽标/大小/修订）→ 选中详情回读
   （引用计数/sha256/修订）→ 取消固定 → 再固定 → 外部推进修订后 UI 撞 409 →
   重读详情并以最新修订重试成功 → 服务端回读一致；下载按当前内容返回（内容比对）。
2. 分页与详情切换：25 个对象两页读完（id 游标，limit 20，加载更多读完即隐藏）；
   切换选中对象详情整体重建；未知对象详情 404 合同直探。

隔离实例；对象经真实上传接口产生（无需种子）。对象按 id（UUID）序排列，卡片顺序与
上传顺序无关，断言一律基于类型/大小/修订/sha256 等元数据而非插入位置。
"""

from __future__ import annotations

import runpy
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from omni_test_support.paths import REPOSITORY_ROOT
from playwright.sync_api import expect

WORKWEB_DEV = REPOSITORY_ROOT / "WorkWeb/dev.py"


@pytest.fixture
def objects_server(tmp_path):
    """启动 WorkWeb 隔离实例（离线 fixture 模型）。"""
    from omni.composition.http import http_app

    app = http_app(tmp_path, model=None)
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
            deadline = time.monotonic() + 180
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            assert server.started, "WorkWeb development server failed to start"
            token = (tmp_path / "run/owner.token").read_text(encoding="utf-8").strip()
            yield origin, token, tmp_path
        finally:
            server.should_exit = True
            thread.join(15)
            assert not thread.is_alive(), "WorkWeb server leaked its runtime"


def headers(token):
    return {"Authorization": "Bearer " + token}


def upload_object(page, base, token, content: bytes, mime="text/plain", pinned=True):
    url = base + "/objects" + ("" if pinned else "?pinned=false")
    response = page.request.post(url, headers={**headers(token), "Content-Type": mime}, data=content)
    assert response.status == 201, response.text()
    return response.json()


def open_objects(page):
    page.wait_for_function("() => !document.querySelector('[data-page=\"files\"]').disabled", timeout=60000)
    page.get_by_role("button", name="工具与文件", exact=True).click()
    expect(page.locator("#work-title")).to_have_text("工具与文件")
    expect(page.locator("#objects-section")).to_be_visible()


def test_objects_list_pin_and_download(objects_server, ui_browser):
    """列表/详情/固定闭环 + 409 重读重试 + 下载内容比对；404 合同直探。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = objects_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        upload_object(page, base, token, "阿尔法对象内容".encode("utf-8"))
        beta = upload_object(page, base, token, b"beta-bytes-2", mime="application/octet-stream")
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_objects(page)
        expect(page.locator("#objects-list article")).to_have_count(2, timeout=60000)
        expect(page.locator("#objects-status")).to_contain_text("已读 2 个对象")
        # 卡片：固定徽标 + 类型 + 大小 + 修订（对象只显示元数据，不含正文）
        expect(page.locator("#objects-list article", has_text="application/octet-stream")).to_have_count(1)
        expect(page.locator("#objects-list article", has_text="21 B")).to_have_count(1)
        # 选中详情：引用计数/修订/未固定过期时间
        page.locator("#objects-list article", has_text="application/octet-stream").get_by_role(
            "button", name="查看详情"
        ).click()
        expect(page.locator("#objects-detail")).to_contain_text("application/octet-stream", timeout=60000)
        expect(page.locator("#objects-detail")).to_contain_text("12 B")
        expect(page.locator("#objects-detail")).to_contain_text("修订 1")
        expect(page.locator("#objects-detail")).to_contain_text("引用 0 处")
        expect(page.locator("#objects-detail")).to_contain_text("sha256 ")
        expect(page.locator("#objects-detail")).to_contain_text("未固定过期时间")
        expect(page.locator("#objects-pin")).to_have_text("取消固定")
        # 取消固定 → revision 2；服务端回读
        page.locator("#objects-pin").click()
        expect(page.locator("#objects-status")).to_contain_text("已取消固定", timeout=60000)
        expect(page.locator("#objects-detail")).to_contain_text("修订 2")
        expect(page.locator("#objects-pin")).to_have_text("固定")
        row = page.request.get(base + "/objects/" + beta["id"], headers=headers(token)).json()
        assert row["pinned"] is False and row["revision"] == 2, row
        # 再固定 → revision 3
        page.locator("#objects-pin").click()
        expect(page.locator("#objects-status")).to_contain_text("已固定", timeout=60000)
        row = page.request.get(base + "/objects/" + beta["id"], headers=headers(token)).json()
        assert row["pinned"] is True and row["revision"] == 3, row
        # 外部推进修订 → UI 沿旧快照（已固定 rev3）点击「取消固定」撞 409 →
        # 重读详情并以最新修订重放同一动作（取消固定）成功 → 服务端回读一致
        page.request.put(
            base + "/objects/" + beta["id"] + "/pin", headers=headers(token), data={"pinned": False, "revision": 3}
        )
        page.locator("#objects-pin").click()
        expect(page.locator("#objects-status")).to_contain_text("已取消固定", timeout=60000)
        expect(page.locator("#objects-detail")).to_contain_text("修订 5")
        row = page.request.get(base + "/objects/" + beta["id"], headers=headers(token)).json()
        assert row["pinned"] is False and row["revision"] == 5, row
        # 下载：内容与上传一致
        with page.expect_download() as download_info:
            page.locator("#objects-download").click()
        download = download_info.value
        assert download.suggested_filename.startswith("object-"), download.suggested_filename
        assert download.path().read_bytes() == b"beta-bytes-2"
        # 未知对象 404 合同直探
        missing = page.request.get(base + "/objects/11111111-1111-6111-8111-111111111111", headers=headers(token))
        assert missing.status == 404, missing.text()
    finally:
        context.close()


def test_objects_pagination_and_switch(objects_server, ui_browser):
    """25 个对象两页读完（id 游标 limit 20，加载更多读完即隐藏）；切换选中对象详情整体重建。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = objects_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        for index in range(25):
            upload_object(page, base, token, f"bulk-object-{index:02d}".encode("utf-8"))
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_objects(page)
        expect(page.locator("#objects-list article")).to_have_count(20, timeout=60000)
        expect(page.locator("#objects-more")).to_be_visible()
        page.locator("#objects-more").click()
        expect(page.locator("#objects-list article")).to_have_count(25)
        expect(page.locator("#objects-more")).to_be_hidden()
        # 服务端回读：25 条无游标
        server_page = page.request.get(base + "/objects?limit=100", headers=headers(token)).json()
        assert len(server_page["items"]) == 25 and server_page["next_after"] is None, server_page
        # 选中 → 切换另一对象：详情整体重建（sha256 行变化），旧快照不残留
        page.locator("#objects-list article").first.get_by_role("button", name="查看详情").click()
        expect(page.locator("#objects-detail")).to_contain_text("修订 1", timeout=60000)
        first_detail = page.locator("#objects-detail").text_content()
        assert "sha256 " in first_detail, first_detail
        page.locator("#objects-list article").nth(2).get_by_role("button", name="查看详情").click()
        # 详情快照异步回读：等文本整体变化（同型断言竞态，沿 W10.4 drift 修法）
        expect(page.locator("#objects-detail")).not_to_have_text(first_detail, timeout=60000)
        second_detail = page.locator("#objects-detail").text_content()
        assert second_detail != first_detail, (first_detail, second_detail)
        assert "引用 0 处" in second_detail, second_detail
    finally:
        context.close()
