"""MCP 配置创建引导与显式连接（WorkWeb 工具与文件页 MCP 服务器区块，W10.1）。

两项覆盖：
1. 连接生命周期：经配置页合同新建 MCP 配置（stdio fixture 服务器，本机子进程）→ 区块选择 →
   显式连接 → connected + 工具目录计数 → 断开（确认框）→ 重置幂等 → 服务端逐步回读。
2. 冲突与失败回执：外部推进配置修订 → UI 连接撞 409 → 重读后再连接成功；
   crash_at_start 服务器 → 连接失败是合同内回执 connected=false + error_code 如实显示。

隔离传输：stdio fixture 服务器脚本（从不联网）；打开区块不会自动连接。
"""

from __future__ import annotations

import json
import runpy
import socket
import threading
import time

import pytest
import uvicorn
from omni_test_support.paths import REPOSITORY_ROOT
from omni_test_support.v2.v2_mcp_helpers import stdio_server
from playwright.sync_api import expect

WORKWEB_DEV = REPOSITORY_ROOT / "WorkWeb/dev.py"


@pytest.fixture
def mcp_server(tmp_path):
    """启动 WorkWeb 隔离实例（离线 fixture 模型；MCP 走默认 stdio 传输）。"""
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


def open_mcp(page):
    page.wait_for_function("() => !document.querySelector('[data-page=\"files\"]').disabled", timeout=60000)
    page.get_by_role("button", name="工具与文件", exact=True).click()
    expect(page.locator("#work-title")).to_have_text("工具与文件")
    expect(page.locator("#mcp-section")).to_be_visible()


def create_mcp_configuration(page, base, token, folder, identity, mode="ok"):
    value, _ = stdio_server(folder / identity, mode=mode)
    body = {"kind": "mcp", "name": "mcp-" + identity, "enabled": True, "value": value}
    response = page.request.post(base + "/configurations", headers=headers(token), data=body)
    assert response.status == 201, response.text()
    return response.json()


def test_mcp_connect_lifecycle_and_conflict(mcp_server, ui_browser):
    """连接 → 目录计数 → 断开 → 重置幂等；外部推进修订 → 409 重读后再连接成功。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = mcp_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        config = create_mcp_configuration(page, base, token, home, "alpha")
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_mcp(page)
        expect(page.locator("#mcp-server-select option")).to_have_count(2, timeout=60000)
        page.locator("#mcp-server-select").select_option(config["id"])
        expect(page.locator("#mcp-work-status")).to_contain_text("已读取「mcp-alpha」")
        expect(page.locator("#mcp-work-detail")).to_contain_text("本地命令")
        expect(page.locator("#mcp-work-detail")).to_contain_text("配置修订 1")
        # 连接：绑定配置快照修订；成功后目录 3 个工具
        page.locator("#mcp-work-connect").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("已连接「mcp-alpha」", timeout=60000)
        expect(page.locator("#mcp-work-detail")).to_contain_text("目录 3 个工具")
        expect(page.locator("#mcp-server-select")).to_contain_text("已连接")
        overview = page.request.get(base + "/mcp/servers", headers=headers(token)).json()
        row = next(item for item in overview["items"] if item["config_id"] == config["id"])
        assert row["state"] == "ready" and row["tool_count"] == 3, row
        # 连接成功后按钮禁用；断开走确认框
        expect(page.locator("#mcp-work-connect")).to_be_disabled()
        page.locator("#mcp-work-disconnect").click()
        expect(page.locator("#mcp-action-dialog")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("#mcp-action-dialog")).not_to_be_visible()
        row = next(
            item
            for item in page.request.get(base + "/mcp/servers", headers=headers(token)).json()["items"]
            if item["config_id"] == config["id"]
        )
        assert row["state"] == "ready", row["state"]
        page.locator("#mcp-work-disconnect").click()
        page.locator("#mcp-action-confirm").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("已断开「mcp-alpha」")
        expect(page.locator("#mcp-server-select")).to_contain_text("未连接")
        row = next(
            item
            for item in page.request.get(base + "/mcp/servers", headers=headers(token)).json()["items"]
            if item["config_id"] == config["id"]
        )
        assert row["state"] == "idle", row["state"]
        # 重置幂等：状态行如实报告，不产生新状态
        page.locator("#mcp-work-reset").click()
        page.locator("#mcp-action-confirm").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("已重置「mcp-alpha」")
        row = next(
            item
            for item in page.request.get(base + "/mcp/servers", headers=headers(token)).json()["items"]
            if item["config_id"] == config["id"]
        )
        assert row["state"] == "idle", row["state"]
        # 外部推进修订（编辑配置值）→ UI 连接撞 409 → 重读后再连接成功
        edited = page.request.put(
            base + "/configurations/" + config["id"],
            headers=headers(token),
            data={
                "name": config["name"],
                "enabled": True,
                "revision": config["revision"],
                "value": {**config["value"], "command": config["value"]["command"]},
            },
        )
        assert edited.status == 200, edited.text()
        page.locator("#mcp-work-connect").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("连接冲突（409）")
        expect(page.locator("#mcp-work-detail")).to_contain_text("配置修订 2")
        page.locator("#mcp-work-connect").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("已连接「mcp-alpha」", timeout=60000)
        row = next(
            item
            for item in page.request.get(base + "/mcp/servers", headers=headers(token)).json()["items"]
            if item["config_id"] == config["id"]
        )
        assert row["state"] == "ready" and row["tool_count"] == 3, row
    finally:
        context.close()


def test_mcp_connect_failure_receipt(mcp_server, ui_browser):
    """crash_at_start 服务器：连接失败是合同内回执 connected=false + error_code 如实显示。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = mcp_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        config = create_mcp_configuration(page, base, token, home, "crash", mode="crash_at_start")
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_mcp(page)
        expect(page.locator("#mcp-server-select option")).to_have_count(2, timeout=60000)
        page.locator("#mcp-server-select").select_option(config["id"])
        expect(page.locator("#mcp-work-status")).to_contain_text("已读取「mcp-crash」")
        page.locator("#mcp-work-connect").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("连接未成功（", timeout=60000)
        expect(page.locator("#mcp-server-select")).to_contain_text("连接失败")
        row = next(
            item
            for item in page.request.get(base + "/mcp/servers", headers=headers(token)).json()["items"]
            if item["config_id"] == config["id"]
        )
        assert row["state"] == "failed" and row["error_code"], row
        # 重置状态清错误码（幂等路径）
        page.locator("#mcp-work-reset").click()
        page.locator("#mcp-action-confirm").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("已重置「mcp-crash」")
        row = next(
            item
            for item in page.request.get(base + "/mcp/servers", headers=headers(token)).json()["items"]
            if item["config_id"] == config["id"]
        )
        assert row["state"] == "idle" and not row["error_code"], row
    finally:
        context.close()


def custom_tool(index):
    return {
        "name": f"tool_{index:02d}",
        "description": f"fixture tool {index}",
        "inputSchema": {"type": "object", "properties": {"v": {"type": "string"}}, "additionalProperties": False},
    }


BULK_SERVER = r"""
import json, sys

TOOLS = json.load(open(sys.argv[1], encoding="utf-8"))
for line in sys.stdin:
    request = json.loads(line)
    method, identity = request.get("method"), request.get("id")
    if method == "initialize":
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": identity, "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "bulk", "version": "1"}}}) + "\n")
        sys.stdout.flush()
    elif method == "notifications/initialized":
        continue
    elif method == "tools/list":
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": identity, "result": {"tools": TOOLS}}) + "\n")
        sys.stdout.flush()
    else:
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": identity, "error": {"code": -32601, "message": "unused"}}) + "\n")
        sys.stdout.flush()
"""


def create_mcp_value(folder, mode="ok", tools=None):
    """stdio 配置；tools 传入时写目录文件（MCP arguments 每项限 1000 字节，不能内联大目录）。"""
    import sys

    from omni_test_support.v2.v2_mcp_helpers import STDIO_SERVER, TOOLS

    folder.mkdir(parents=True, exist_ok=True)
    script = folder / "server.py"
    if tools is None:
        script.write_text(STDIO_SERVER, encoding="utf-8")
        return {
            "transport": "stdio",
            "command": sys.executable,
            "arguments": [str(script), mode, json.dumps(TOOLS, ensure_ascii=False), ""],
            "endpoint": "",
            "auth_mode": "none",
            "credential_ref": "",
        }
    script.write_text(BULK_SERVER, encoding="utf-8")
    catalog = folder / "tools.json"
    catalog.write_text(json.dumps(tools, ensure_ascii=False), encoding="utf-8")
    return {
        "transport": "stdio",
        "command": sys.executable,
        "arguments": [str(script), str(catalog)],
        "endpoint": "",
        "auth_mode": "none",
        "credential_ref": "",
    }


def test_mcp_catalog_authorize_lifecycle(mcp_server, ui_browser):
    """目录卡片与授权徽标；审查依据必填；授予→只读→撤销；服务端回读授权清单。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = mcp_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        value, _ = stdio_server(home / "alpha", mode="ok")
        config = page.request.post(
            base + "/configurations",
            headers=headers(token),
            data={"kind": "mcp", "name": "mcp-alpha", "enabled": True, "value": value},
        ).json()
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_mcp(page)
        expect(page.locator("#mcp-server-select option")).to_have_count(2, timeout=60000)
        page.locator("#mcp-server-select").select_option(config["id"])
        expect(page.locator("#mcp-work-status")).to_contain_text("已读取「mcp-alpha」")
        # 未连接时目录区显示引导文案
        expect(page.locator("#mcp-catalog")).to_contain_text("连接并发现工具目录后")
        page.locator("#mcp-work-connect").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("已连接「mcp-alpha」", timeout=60000)
        # 详情重读后目录区自动加载：3 个工具卡片
        expect(page.locator("#mcp-catalog article")).to_have_count(3, timeout=60000)
        expect(page.locator("#mcp-catalog-status")).to_contain_text("目录指纹 ")
        expect(page.locator("#mcp-catalog-status")).to_contain_text("已授权 0 个工具")
        # 审查依据必填
        grant_button = page.locator("#mcp-catalog article", has_text="search").get_by_role("button", name="授予授权")
        grant_button.click()
        expect(page.locator("#mcp-catalog-status")).to_contain_text("审查依据必填")
        # 填依据后授予
        page.locator("#mcp-evidence").fill("已核对 search 的 inputSchema 与描述，范围最小")
        grant_button.click()
        expect(page.locator("#mcp-catalog-status")).to_contain_text("已授权「search」")
        expect(page.locator("#mcp-catalog article", has_text="search").locator(".badge").first).to_have_text("已授权")
        catalog = page.request.get(base + "/mcp/servers/" + config["id"] + "/catalog", headers=headers(token)).json()
        assert catalog["authorized"] == ["search"], catalog["authorized"]
        # 勾只读再撤销 → 服务端授权清空
        page.locator("#mcp-catalog article", has_text="search").get_by_role("checkbox", name="只读").check()
        page.locator("#mcp-catalog article", has_text="search").get_by_role("button", name="撤销授权").click()
        expect(page.locator("#mcp-catalog-status")).to_contain_text("已撤销「search」")
        expect(page.locator("#mcp-catalog article", has_text="search").locator(".badge").first).to_have_text("未授权")
        catalog = page.request.get(base + "/mcp/servers/" + config["id"] + "/catalog", headers=headers(token)).json()
        assert catalog["authorized"] == [], catalog["authorized"]
    finally:
        context.close()


def test_mcp_catalog_pagination(mcp_server, ui_browser):
    """21 个自定义工具两页读完（position 游标），第 21 个授予成功。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = mcp_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        tools = [custom_tool(index) for index in range(1, 22)]
        value = create_mcp_value(home / "bulk", mode="ok", tools=tools)
        config = page.request.post(
            base + "/configurations",
            headers=headers(token),
            data={"kind": "mcp", "name": "mcp-bulk", "enabled": True, "value": value},
        ).json()
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_mcp(page)
        # 深夜负载下列表可能 10s 超时；显式刷新重试一次
        try:
            expect(page.locator("#mcp-server-select option")).to_have_count(2, timeout=60000)
        except AssertionError:
            page.locator("#mcp-work-refresh").click()
            expect(page.locator("#mcp-server-select option")).to_have_count(2, timeout=60000)
        page.locator("#mcp-server-select").select_option(config["id"])
        expect(page.locator("#mcp-work-status")).to_contain_text("已读取「mcp-bulk」")
        page.locator("#mcp-work-connect").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("已连接「mcp-bulk」", timeout=60000)
        # 第一页 20；加载更多读完第 21 个
        expect(page.locator("#mcp-catalog article")).to_have_count(20, timeout=60000)
        expect(page.locator("#mcp-catalog-more")).to_be_visible()
        batch = page.locator("#mcp-authorization-batch")
        expect(batch).to_be_disabled()
        first = page.locator("#mcp-catalog article", has=page.get_by_role("heading", name="tool_01"))
        first.get_by_role("checkbox", name="在批量保存中授权 tool_01").check()
        first.get_by_role("checkbox", name="只读").check()
        page.locator("#mcp-catalog-more").click()
        expect(page.locator("#mcp-catalog article")).to_have_count(21)
        expect(page.locator("#mcp-catalog-more")).to_be_hidden()
        expect(first.get_by_role("checkbox", name="在批量保存中授权 tool_01")).to_be_checked()
        expect(first.get_by_role("checkbox", name="只读")).to_be_checked()
        # 第 21 个工具授予成功（游标后的工具同样可决定）
        page.locator("#mcp-evidence").fill("已核对 tool_21 的 inputSchema 与描述")
        page.locator("#mcp-catalog article", has_text="tool_21").get_by_role("button", name="授予授权").click()
        expect(page.locator("#mcp-catalog-status")).to_contain_text("已授权「tool_21」")
        catalog = page.request.get(
            base + "/mcp/servers/" + config["id"] + "/catalog?limit=50", headers=headers(token)
        ).json()
        assert catalog["authorized"] == ["tool_21"], catalog["authorized"]

        # 批量替换在同一目录完整读完后才可提交，明确显示本次授予与撤销的工具。
        expect(page.locator("#mcp-catalog-more")).to_be_visible()
        page.locator("#mcp-catalog-more").click()
        last = page.locator("#mcp-catalog article", has=page.get_by_role("heading", name="tool_21"))
        last.get_by_role("checkbox", name="在批量保存中授权 tool_21").uncheck()
        first.get_by_role("checkbox", name="在批量保存中授权 tool_01").check()
        first.get_by_role("checkbox", name="只读").check()
        batch.click()
        expect(page.locator("#mcp-action-cancel")).to_be_focused()
        expect(page.locator("#mcp-action-items")).to_contain_text("tool_01 · 只读")
        expect(page.locator("#mcp-action-items")).to_contain_text("tool_21 · 撤销")
        with page.expect_response(
            lambda item: item.url.endswith("/authorization") and item.request.method == "PUT"
        ) as write:
            page.locator("#mcp-action-confirm").click()
        assert write.value.ok, write.value.text()
        body = write.value.request.post_data_json
        assert body["catalog_fingerprint"] == catalog["catalog"]["fingerprint"]
        first_id = next(tool["tool_id"] for tool in catalog["items"] if tool["name"] == "tool_01")
        assert body["tools"] == [{"tool_id": first_id, "read_only": True}]
        expect(page.locator("#mcp-catalog-status")).to_contain_text("实例回执授权 1 项工具")
        fresh = page.request.get(base + "/mcp/servers/" + config["id"] + "/catalog", headers=headers(token)).json()
        assert fresh["authorized"] == ["tool_01"]
    finally:
        context.close()


def test_mcp_tool_decision_fingerprint_conflict(mcp_server, ui_browser):
    """重连后目录指纹变化（drift fixture）→ UI 沿旧指纹决定撞 409 → 目录重读后再授予成功。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = mcp_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        value, _ = stdio_server(home / "drift", mode="drift")
        config = page.request.post(
            base + "/configurations",
            headers=headers(token),
            data={"kind": "mcp", "name": "mcp-drift", "enabled": True, "value": value},
        ).json()
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_mcp(page)
        expect(page.locator("#mcp-server-select option")).to_have_count(2, timeout=60000)
        page.locator("#mcp-server-select").select_option(config["id"])
        expect(page.locator("#mcp-work-status")).to_contain_text("已读取「mcp-drift」")
        page.locator("#mcp-work-connect").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("已连接「mcp-drift」", timeout=60000)
        expect(page.locator("#mcp-catalog article")).to_have_count(3, timeout=60000)
        # 状态行在卡片渲染后写入：等它出现再取旧指纹，避免读到空白或残留
        expect(page.locator("#mcp-catalog-status")).to_contain_text("目录指纹 ", timeout=60000)
        old_fingerprint = page.locator("#mcp-catalog-status").text_content()
        # 断开 → 触发 drift 文件 → 重连产生新指纹；UI 连接成功后自动重读目录（防 409 的正常路径）
        page.locator("#mcp-work-disconnect").click()
        page.locator("#mcp-action-confirm").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("已断开")
        (home / "drift" / "drift-enabled").write_text("1", encoding="utf-8")
        page.locator("#mcp-work-connect").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("已连接「mcp-drift」", timeout=60000)
        # 重连后目录重读：状态行更新晚于卡片渲染，用 expect 自动重试等待文本变化（修断言竞态）
        expect(page.locator("#mcp-catalog-status")).not_to_have_text(old_fingerprint, timeout=60000)
        new_status = page.locator("#mcp-catalog-status").text_content()
        assert new_status and "目录指纹 " in new_status, (old_fingerprint, new_status)
        # 服务端合同：沿旧指纹的逐工具决定 409 mcp_catalog_changed（UI 自动重读消除了这一窗口）
        tool_id = page.request.get(base + "/mcp/servers/" + config["id"] + "/catalog", headers=headers(token)).json()[
            "items"
        ][0]["tool_id"]
        external = page.request.put(
            base + "/mcp/servers/" + config["id"] + "/tools/" + tool_id + "/authorization",
            headers=headers(token),
            data={
                "catalog_fingerprint": "0" * 64,
                "read_only": False,
                "authorized": True,
                "evidence": "stale fingerprint probe",
            },
        )
        assert external.status == 409, external.text()
        # UI 沿新指纹授予成功
        page.locator("#mcp-evidence").fill("已核对 search 的 inputSchema 与描述")
        page.locator("#mcp-catalog article", has_text="search").get_by_role("button", name="授予授权").click()
        expect(page.locator("#mcp-catalog-status")).to_contain_text("已授权「search」")
        catalog = page.request.get(base + "/mcp/servers/" + config["id"] + "/catalog", headers=headers(token)).json()
        assert catalog["authorized"] == ["search"], catalog["authorized"]
    finally:
        context.close()


def seed_mcp_calls(home, agent, config_id, specs):
    """单事务直连种子 MCP 调用记录：真实 run→capture→prepare_action 链，begin→(dispatched)→finish。

    specs: [(writes, state, error_code, text_chars, truncated, duration_ms), ...]
    search 授权只读（writes=False）、write 授权可写（writes=True）；写动作挂待审批，
    run 种完即取消，引擎不再推进。denied 从 prepared 直接转移（合同状态机）；
    unknown/failed/denied 必须带 error_code。
    """
    import asyncio

    from omni.adapters.persistence.database import Database
    from omni.adapters.platform.runtime.paths import InstancePaths
    from omni.adapters.primitives import SystemClock, UUIDs
    from omni.domain.mcp import tool_spec as mcp_tool_spec

    paths = InstancePaths.resolve(home)
    db = Database(paths.database, SystemClock(), UUIDs(), objects_root=paths.objects)

    async def run():
        def work(unit):
            server = unit._mcp_server(agent, config_id)
            assert server is not None, "seed_mcp_calls 需要已存在服务器行（先连接一次）"
            fingerprint = str(server["fingerprint"])
            tools = {
                str(item["name"]): str(item["tool_id"])
                for item in unit.mcp_catalog_page(agent, config_id, -1, 100)["items"]
            }
            unit.mcp_tool_decision(
                agent,
                config_id,
                tools["search"],
                authorized=True,
                read_only=True,
                catalog_fingerprint=fingerprint,
                evidence="seed: verified read-only schema",
            )
            unit.mcp_tool_decision(
                agent,
                config_id,
                tools["write"],
                authorized=True,
                read_only=False,
                catalog_fingerprint=fingerprint,
                evidence="seed: verified write schema",
            )
            receipt = unit.accept_turn(
                agent, None, "mcp-calls-seed-" + config_id[:8], "种子回合：生成 MCP 调用记录", {}
            )
            run_id = str(receipt["run_id"])
            claim = next(row for row in unit.claim_runs(1) if row["id"] == run_id)
            unit.start_claimed_run(agent, run_id, claim["claim_token"], claim["lease_fence"])
            unit.transition(agent, run_id, "running")
            unit.mcp_run_capture(agent, run_id)
            captures = {}
            for row in unit.mcp_run_tools(agent, run_id):
                # 暴露名带命名空间（mcp__<slug>__<tool>）；按后缀映射回基础工具名。
                captures[str(row["name"]).rsplit("__", 1)[-1]] = row
            assert "search" in captures and "write" in captures, sorted(captures)
            policy = unit.settings(agent)["policy_revision"]
            ids = []
            for writes, state, error_code, text_chars, truncated, duration_ms in specs:
                capture = captures["write"] if writes else captures["search"]
                action = unit.prepare_action(agent, run_id, mcp_tool_spec(capture), {}, policy)
                if writes:
                    # 写动作让 run 转入 waiting_approval；转回 running 以便继续种子，最终仍可取消。
                    unit.transition(agent, run_id, "running")
                binding = {
                    "server_id": str(capture["server_id"]),
                    "tool_id": str(capture["tool_id"]),
                    "name": str(capture["name"]),
                    "writes": bool(capture["writes"]),
                }
                call = unit.mcp_call_begin(agent, run_id, str(action["id"]), binding)
                if state == "denied":
                    unit.mcp_call_finish(agent, str(call["id"]), "denied", error_code)
                else:
                    unit.mcp_call_dispatched(agent, str(call["id"]))
                    unit.mcp_call_finish(agent, str(call["id"]), state, error_code, text_chars, truncated, duration_ms)
                ids.append(str(call["id"]))
            unit.transition(agent, run_id, "cancelled")
            return ids

        return await db.write(work)

    # 主线程可能有运行中的事件循环（Playwright 同步 API），种子放独立线程执行。
    result = {}

    def worker():
        try:
            result["ids"] = asyncio.run(run())
        except BaseException as exc:  # noqa: BLE001 - 原样带回主线程断言
            result["error"] = exc
        finally:
            result["closed"] = asyncio.run(db.close())

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join(120)
    assert thread.is_alive() is False, "种子线程超时"
    if "error" in result:
        raise result["error"]
    return result["ids"]


def test_mcp_calls_history_and_health(mcp_server, ui_browser):
    """调用记录生命周期：未连接引导 + API 404 → 连接后健康快照 → 种子记录状态/写徽标/截断/错误码如实显示 → 切换对象清理。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = mcp_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        value, _ = stdio_server(home / "alpha", mode="ok")
        config = page.request.post(
            base + "/configurations",
            headers=headers(token),
            data={"kind": "mcp", "name": "mcp-alpha", "enabled": True, "value": value},
        ).json()
        beta = create_mcp_configuration(page, base, token, home, "beta")
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_mcp(page)
        expect(page.locator("#mcp-server-select option")).to_have_count(3, timeout=60000)
        page.locator("#mcp-server-select").select_option(config["id"])
        expect(page.locator("#mcp-work-status")).to_contain_text("已读取「mcp-alpha」")
        # 未连接：调用记录区显示引导文案，不发注定失败的请求；合同上无服务器行时 API 404
        expect(page.locator("#mcp-calls")).to_contain_text("该服务器还没有连接过")
        missing = page.request.get(base + "/mcp/servers/" + config["id"] + "/calls", headers=headers(token))
        assert missing.status == 404, missing.text()
        page.locator("#mcp-work-connect").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("已连接「mcp-alpha」", timeout=60000)
        # 连接后健康快照与空态
        expect(page.locator("#mcp-calls")).to_contain_text("尚无调用记录", timeout=60000)
        expect(page.locator("#mcp-health-line")).to_contain_text("健康快照：")
        expect(page.locator("#mcp-health-line")).to_contain_text("在途业务")
        expect(page.locator("#mcp-health-line")).to_contain_text("常驻会话 1/")
        # 种子五条覆盖终态：done（读/写+截断）/failed/unknown/denied
        seed_mcp_calls(
            home,
            agent,
            config["id"],
            [
                (False, "done", "", 128, False, 42),
                (True, "done", "", 2048, True, 120),
                (False, "failed", "mcp_tool_error", 0, False, 15),
                (False, "unknown", "mcp_restart_unknown", 0, False, 0),
                (False, "denied", "mcp_not_authorized", 0, False, 3),
            ],
        )
        page.locator("#mcp-calls-refresh").click()
        expect(page.locator("#mcp-calls-status")).to_contain_text("已读 5 条")
        expect(page.locator("#mcp-calls article")).to_have_count(5)
        # 状态徽标与关键事实如实标注
        write_card = page.locator("#mcp-calls article", has_text="write").filter(has_text="2048 字符")
        expect(write_card.locator('.badge[data-call-state="done"]')).to_have_text("已完成")
        expect(write_card.locator(".badge", has_text="写操作")).to_have_count(1)
        expect(write_card).to_contain_text("2048 字符（截断）")
        failed_card = page.locator("#mcp-calls article", has_text="mcp_tool_error")
        expect(failed_card.locator('.badge[data-call-state="failed"]')).to_have_text("失败")
        expect(failed_card).to_contain_text("错误码 mcp_tool_error")
        unknown_card = page.locator("#mcp-calls article", has_text="mcp_restart_unknown")
        expect(unknown_card.locator('.badge[data-call-state="unknown"]')).to_have_text("结果未知")
        denied_card = page.locator("#mcp-calls article", has_text="mcp_not_authorized")
        expect(denied_card.locator('.badge[data-call-state="denied"]')).to_have_text("已拒绝")
        done_card = page.locator("#mcp-calls article", has_text="128 字符")
        expect(done_card.locator('.badge[data-call-state="done"]')).to_have_text("已完成")
        expect(done_card).to_contain_text("42 ms")
        # 服务端回读：5 条，不满页无游标
        server_page = page.request.get(base + "/mcp/servers/" + config["id"] + "/calls", headers=headers(token)).json()
        assert len(server_page["items"]) == 5 and server_page["next_after"] is None, server_page
        # 切换到从未连接的 beta：记录区清空并回引导；切回 alpha 记录恢复
        page.locator("#mcp-server-select").select_option(beta["id"])
        expect(page.locator("#mcp-calls")).to_contain_text("该服务器还没有连接过")
        expect(page.locator("#mcp-calls article")).to_have_count(0)
        page.locator("#mcp-server-select").select_option(config["id"])
        expect(page.locator("#mcp-calls article")).to_have_count(5, timeout=60000)
    finally:
        context.close()


def test_mcp_calls_pagination_and_disconnect_keeps_history(mcp_server, ui_browser):
    """55 条记录两页读完（id 游标 limit 50）；断开后历史记录保留；健康快照随断开刷新。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = mcp_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        value, _ = stdio_server(home / "bulk", mode="ok")
        config = page.request.post(
            base + "/configurations",
            headers=headers(token),
            data={"kind": "mcp", "name": "mcp-bulk", "enabled": True, "value": value},
        ).json()
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_mcp(page)
        expect(page.locator("#mcp-server-select option")).to_have_count(2, timeout=60000)
        page.locator("#mcp-server-select").select_option(config["id"])
        expect(page.locator("#mcp-work-status")).to_contain_text("已读取「mcp-bulk」")
        page.locator("#mcp-work-connect").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("已连接「mcp-bulk」", timeout=60000)
        expect(page.locator("#mcp-calls")).to_contain_text("尚无调用记录", timeout=60000)
        seed_mcp_calls(home, agent, config["id"], [(False, "done", "", 64, False, index) for index in range(1, 56)])
        # 第一页 50 条 + 加载更多
        page.locator("#mcp-calls-refresh").click()
        expect(page.locator("#mcp-calls article")).to_have_count(50, timeout=60000)
        expect(page.locator("#mcp-calls-more")).to_be_visible()
        expect(page.locator("#mcp-calls-status")).to_contain_text("已读 50 条")
        page.locator("#mcp-calls-more").click()
        expect(page.locator("#mcp-calls article")).to_have_count(55)
        expect(page.locator("#mcp-calls-more")).to_be_hidden()
        # 服务端回读：55 条
        server_page = page.request.get(
            base + "/mcp/servers/" + config["id"] + "/calls?limit=100", headers=headers(token)
        ).json()
        assert len(server_page["items"]) == 55 and server_page["next_after"] is None, server_page
        # 断开（确认框）后历史记录保留，状态回未连接
        page.locator("#mcp-work-disconnect").click()
        page.locator("#mcp-action-confirm").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("已断开「mcp-bulk」")
        expect(page.locator("#mcp-calls article")).to_have_count(55)
        expect(page.locator("#mcp-server-select")).to_contain_text("未连接")
        # 健康快照仍在（断开后会话清空，快照如实显示）
        expect(page.locator("#mcp-health-line")).to_contain_text("健康快照：")
    finally:
        context.close()


class FakeOAuthProvider:
    """本机假 OAuth 提供方：受保护资源/授权服务器元数据、动态注册、授权跳转与令牌端点（从不外发）。"""

    def __init__(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from urllib.parse import parse_qs, urlencode, urlsplit

        provider = self

        class Handler(BaseHTTPRequestHandler):
            def _json(self, payload, status=200):
                body = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = urlsplit(self.path).path
                if path.startswith("/.well-known/oauth-protected-resource"):
                    provider.hits["resource"] += 1
                    self._json({"resource": "mcp", "authorization_servers": [provider.issuer]})
                elif path == "/.well-known/oauth-authorization-server":
                    provider.hits["metadata"] += 1
                    self._json(
                        {
                            "issuer": provider.issuer,
                            "authorization_endpoint": provider.issuer + "/authorize",
                            "token_endpoint": provider.issuer + "/token",
                            "registration_endpoint": provider.issuer + "/register",
                            "scopes_supported": ["notes:read", "notes:write"],
                        }
                    )
                elif path == "/authorize":
                    provider.hits["authorize"] += 1
                    query = parse_qs(urlsplit(self.path).query)
                    redirect_uri = query["redirect_uri"][0]
                    state = query["state"][0]
                    provider.states.append(state)
                    sep = "&" if urlsplit(redirect_uri).query else "?"
                    self.send_response(302)
                    self.send_header(
                        "Location",
                        redirect_uri
                        + sep
                        + urlencode({"code": "fake-code-" + str(len(provider.states)), "state": state}),
                    )
                    self.end_headers()
                else:
                    self._json({"error": "not_found"}, 404)

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(length)
                if urlsplit(self.path).path == "/register":
                    provider.hits["register"] += 1
                    self._json({"client_id": "test-client"})
                elif urlsplit(self.path).path == "/token":
                    provider.hits["token"] += 1
                    self._json(
                        {
                            "access_token": "at-fake-" + str(provider.hits["token"]),
                            "token_type": "bearer",
                            "expires_in": 3600,
                        }
                    )
                else:
                    self._json({"error": "not_found"}, 404)

            def log_message(self, *args):
                pass

        self.hits = {"resource": 0, "metadata": 0, "authorize": 0, "register": 0, "token": 0}
        self.states = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.issuer = "http://127.0.0.1:" + str(self.server.server_address[1])

    def start(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()


def test_mcp_oauth_loop(mcp_server, ui_browser):
    """OAuth 回环闭环：stdio 422 合同直探 + UI 禁用提示 → oauth 配置发起 → 新标签授权链接 →
    提供方跳回本机回环 → 服务端换令牌（假提供方）→ 授权已完成 → state 单次使用重放 409 → error 回执页 → 重新发起成功。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = mcp_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    provider = FakeOAuthProvider()
    provider.start()
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        stdio_value, _ = stdio_server(home / "alpha", mode="ok")
        stdio_config = page.request.post(
            base + "/configurations",
            headers=headers(token),
            data={"kind": "mcp", "name": "mcp-alpha", "enabled": True, "value": stdio_value},
        ).json()
        remote_config = page.request.post(
            base + "/configurations",
            headers=headers(token),
            data={
                "kind": "mcp",
                "name": "mcp-remote",
                "enabled": True,
                "value": {"transport": "streamable_http", "endpoint": provider.issuer + "/mcp", "auth_mode": "oauth"},
            },
        ).json()
        # stdio 服务器：合同 422 mcp_oauth_not_configured；UI 按钮禁用并如实提示
        rejected = page.request.post(
            base + "/mcp/servers/" + stdio_config["id"] + "/oauth/start", headers=headers(token), data={}
        )
        assert rejected.status == 422, rejected.text()
        assert "mcp_oauth_not_configured" in rejected.text(), rejected.text()
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_mcp(page)
        expect(page.locator("#mcp-server-select option")).to_have_count(3, timeout=60000)
        page.locator("#mcp-server-select").select_option(stdio_config["id"])
        expect(page.locator("#mcp-oauth-area")).to_be_visible()
        expect(page.locator("#mcp-oauth-start")).to_be_disabled()
        expect(page.locator("#mcp-oauth-status")).to_contain_text("未配置远程 OAuth")
        # oauth 配置：按钮可用，发起授权（未连接也能发起——服务器行可缺省）
        page.locator("#mcp-server-select").select_option(remote_config["id"])
        expect(page.locator("#mcp-oauth-start")).to_be_enabled(timeout=60000)
        page.locator("#mcp-oauth-start").click()
        expect(page.locator("#mcp-oauth-status")).to_contain_text("已发起「mcp-remote」的授权", timeout=60000)
        expect(page.locator("#mcp-oauth-link")).to_be_visible()
        authorize_url = page.locator("#mcp-oauth-link").get_attribute("href")
        assert "/authorize?" in authorize_url and "response_type=code" in authorize_url, authorize_url
        assert "client_id=test-client" in authorize_url, authorize_url
        assert "redirect_uri=" in authorize_url and "oauth%2Fcallback" in authorize_url, authorize_url
        state = authorize_url.split("state=")[1].split("&")[0]
        assert provider.hits["metadata"] >= 1 and provider.hits["register"] == 1, provider.hits
        # W19：发起后切到 stdio，旧授权链接的可见性、href 与文案必须一起清掉；切回原服务器才恢复其链接。
        page.locator("#mcp-server-select").select_option(stdio_config["id"])
        expect(page.locator("#mcp-oauth-link-row")).to_be_hidden()
        assert page.locator("#mcp-oauth-link").get_attribute("href") is None
        expect(page.locator("#mcp-oauth-link")).to_have_text("")
        expect(page.locator("#mcp-oauth-status")).to_contain_text("未配置远程 OAuth")
        page.locator("#mcp-server-select").select_option(remote_config["id"])
        expect(page.locator("#mcp-oauth-link")).to_be_visible(timeout=60000)
        assert page.locator("#mcp-oauth-link").get_attribute("href") == authorize_url
        expect(page.locator("#mcp-oauth-status")).to_contain_text("已发起「mcp-remote」的授权")
        # 新标签语义同页打开：提供方 302 → 本机回环 → 服务端换令牌 → 完成页
        page.goto(authorize_url)
        expect(page.locator("h1")).to_have_text("MCP 授权")
        expect(page.locator("p")).to_contain_text("授权已完成")
        assert provider.hits["token"] == 1, provider.hits
        detail = page.request.get(base + "/mcp/servers/" + remote_config["id"], headers=headers(token)).json()
        assert detail["state"] == "idle" and detail["authority_epoch"] >= 1, detail
        # state 单次使用：重放同一 state 的回环 → 409 且不回显 code
        page.goto(origin + "/oauth/callback?state=" + state + "&code=stale-code")
        expect(page.locator("p")).to_contain_text("授权未完成")
        # 提供方回执错误：error 参数 → 通用提示页
        page.goto(origin + "/oauth/callback?error=access_denied")
        expect(page.locator("p")).to_contain_text("授权服务返回了错误")
        # 重新发起成功（旧待授权被替换）；完成后 UI 重读状态行与区块仍可用
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_mcp(page)
        page.locator("#mcp-server-select").select_option(remote_config["id"])
        expect(page.locator("#mcp-oauth-start")).to_be_enabled(timeout=60000)
        # W19 完成条件：回环成功后回到原服务器重连；假提供方没有 MCP 端点，连接结果须如实显示。
        page.locator("#mcp-work-connect").click()
        expect(page.locator("#mcp-work-status")).to_contain_text("连接未成功", timeout=60000)
        detail = page.request.get(base + "/mcp/servers/" + remote_config["id"], headers=headers(token)).json()
        assert detail["authority_epoch"] >= 1, detail
        page.locator("#mcp-oauth-start").click()
        expect(page.locator("#mcp-oauth-status")).to_contain_text("已发起「mcp-remote」的授权", timeout=60000)
        second_url = page.locator("#mcp-oauth-link").get_attribute("href")
        assert second_url != authorize_url and "state=" in second_url, second_url
    finally:
        provider.stop()
        context.close()
