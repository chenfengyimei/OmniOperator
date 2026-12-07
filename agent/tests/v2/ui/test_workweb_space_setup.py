"""W05.1 空间创建与重命名的浏览器验收：空实例可建、重命名逐字回读、409 留草稿。

实例里一个空间都没有时，连接视图直接提供「新建空间」：全新默认配置，
不复制现有空间的消息、记忆、模型凭据或权限，创建成功后自动以新空间
重走连接流程并进入主会话。已有空间的重命名入口在实例连接面板；提交
携带读取时的修订号，实例在其他地方先改过名字时返回 409——本地草稿
保留在输入框里，重新打开对话框核对最新名称后可以再次保存。

服务端没有删除空间的端点（外键 RESTRICT），零空间实例由服务端测试
覆盖；这里用路由拦截把首次空间列表伪装为空来驱动页面态，创建与重连
全部走真实实例。

静态 ``/ui/`` 只演示界面；真实创建必须用隔离实例验。
"""

from __future__ import annotations

import json

from playwright.sync_api import expect
from test_workweb_ui import workweb_server as workweb_server


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def _connect(page, origin, token):
    page.goto(f"{origin}/workweb/")
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#owner-token").fill(token)
    page.locator("#connect").click()


def test_late_empty_bootstrap_preserves_open_connection_dialog(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        pending = []

        def agents(route):
            if not pending:
                pending.append(route)
            else:
                route.fulfill(json={"items": []})

        page.route("**/api/v1/agents", agents)
        with page.expect_request("**/api/v1/agents"):
            page.goto(origin + "/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        expect(page.locator("#settings-dialog")).to_be_visible()
        assert len(pending) == 1
        pending[0].fulfill(json={"items": []})
        expect(page.locator("#connection-title")).to_have_text("实例里还没有 Agent 空间")
        expect(page.locator("#settings-dialog")).to_be_visible()
        page.locator("#owner-token").fill(token)
        page.locator("#connect").click()
        expect(page.locator("#settings-dialog")).to_be_hidden()
        expect(page.locator("#connection-action")).to_have_text("新建空间")
    finally:
        context.close()


def test_empty_instance_creates_space_and_enters_main_session(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        api_headers = _headers(token)
        agents = page.request.get(f"{origin}/api/v1/agents", headers=api_headers).json()["items"]
        original = agents[0]
        settings = page.request.get(f"{origin}/api/v1/agents/{original['id']}/settings", headers=api_headers).json()
        response = page.request.put(
            f"{origin}/api/v1/agents/{original['id']}/settings",
            headers=api_headers,
            data={
                "revision": settings["revision"],
                "value": {**settings["value"], "persona": "private-old-space"},
            },
        )
        assert response.ok, response.text()

        # 自动引导和手动连接都可能读取列表：在创建 POST 前始终模拟零空间。
        created = {"done": False}

        def fake_empty(route):
            if route.request.method == "POST":
                created["done"] = True
            if route.request.method == "GET" and not created["done"]:
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"items": []}),
                )
                return
            route.continue_()

        page.route("**/api/v1/agents", fake_empty)
        _connect(page, origin, token)
        expect(page.locator("#settings-dialog")).to_be_hidden()
        expect(page.locator("#connection-title")).to_have_text("实例里还没有 Agent 空间")
        expect(page.locator("#connection-action")).to_have_text("新建空间")

        page.locator("#connection-action").click()
        dialog = page.locator("#agent-name-dialog")
        expect(dialog).to_be_visible()
        expect(page.locator("#agent-name-copy")).to_contain_text("不复制当前空间的消息")
        page.locator("#agent-name-input").fill("研究 🦊")
        page.locator("#agent-name-confirm").click()

        # 创建成功后自动以新空间重走连接流程并进入主会话。
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        expect(page.locator("#session-head")).to_be_visible()

        fresh_list = page.request.get(f"{origin}/api/v1/agents", headers=api_headers).json()["items"]
        assert len(fresh_list) == 2
        created = [row for row in fresh_list if row["name"] == "研究 🦊"]
        assert len(created) == 1
        created_id = created[0]["id"]
        assert created_id != original["id"]

        # 新空间是全新默认配置，不带原空间的私有设定。
        fresh = page.request.get(f"{origin}/api/v1/agents/{created_id}/settings", headers=api_headers).json()
        assert fresh["value"]["persona"] != "private-old-space"
        assert fresh["value"]["model_profile_id"] != settings["value"]["model_profile_id"]

        # 重连一次仍回到新空间；设置面板里重命名入口可用。
        page.get_by_role("button", name="设置", exact=True).click()
        expect(page.locator("#connection-agent")).to_have_text("研究 🦊")
        expect(page.locator("#rename-space")).to_be_visible()
        expect(page.locator("#agent-select")).to_have_value(created_id)
    finally:
        context.close()


def test_rename_space_updates_ui_and_reads_back_verbatim(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        api_headers = _headers(token)
        agent_id = page.request.get(f"{origin}/api/v1/agents", headers=api_headers).json()["items"][0]["id"]
        settings_before = page.request.get(f"{origin}/api/v1/agents/{agent_id}/settings", headers=api_headers).json()

        _connect(page, origin, token)
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#rename-space").click()
        dialog = page.locator("#agent-name-dialog")
        expect(dialog).to_be_visible()
        expect(page.locator("#agent-name-copy")).to_contain_text("当前名称：")
        expect(page.locator("#agent-name-copy")).to_contain_text("只修改显示名称")

        page.locator("#agent-name-input").fill("工作空间")
        page.locator("#agent-name-confirm").click()
        expect(dialog).to_be_hidden()
        expect(page.locator("#connection-agent")).to_have_text("工作空间")

        record = page.request.get(f"{origin}/api/v1/agents/{agent_id}", headers=api_headers).json()
        assert record["name"] == "工作空间"
        settings_after = page.request.get(f"{origin}/api/v1/agents/{agent_id}/settings", headers=api_headers).json()
        assert settings_after == settings_before
        # 单空间实例不渲染切换器；面板显示的当前空间名已同步更新。
        expect(page.locator("#agent-field")).to_be_hidden()
    finally:
        context.close()


def test_rename_conflict_keeps_local_draft_until_rechecked(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        api_headers = _headers(token)
        agent_id = page.request.get(f"{origin}/api/v1/agents", headers=api_headers).json()["items"][0]["id"]

        _connect(page, origin, token)
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#rename-space").click()
        dialog = page.locator("#agent-name-dialog")
        expect(dialog).to_be_visible()
        expect(page.locator("#agent-name-copy")).to_contain_text("当前名称：")

        page.locator("#agent-name-input").fill("my-local-draft")
        # 另一路抢先推进修订号，模拟其他入口已经改过空间。
        record = page.request.get(f"{origin}/api/v1/agents/{agent_id}", headers=api_headers).json()
        response = page.request.put(
            f"{origin}/api/v1/agents/{agent_id}",
            headers=api_headers,
            data={"name": "remote-revision", "revision": record["revision"]},
        )
        assert response.ok, response.text()

        page.locator("#agent-name-confirm").click()
        expect(page.locator("#agent-name-status")).to_contain_text("空间已在其他地方更新")
        assert (
            page.request.get(f"{origin}/api/v1/agents/{agent_id}", headers=api_headers).json()["name"]
            == "remote-revision"
        )

        # 关闭后重开：显示实例最新名称，本地草稿原样还原。
        page.locator("#agent-name-cancel").click()
        expect(dialog).to_be_hidden()
        page.locator("#rename-space").click()
        expect(dialog).to_be_visible()
        expect(page.locator("#agent-name-copy")).to_contain_text("当前名称：remote-revision")
        expect(page.locator("#agent-name-input")).to_have_value("my-local-draft")

        page.locator("#agent-name-confirm").click()
        expect(dialog).to_be_hidden()
        expect(page.locator("#connection-agent")).to_have_text("my-local-draft")
        updated = page.request.get(f"{origin}/api/v1/agents/{agent_id}", headers=api_headers).json()
        assert updated["name"] == "my-local-draft"
        assert updated["revision"] == record["revision"] + 2
    finally:
        context.close()
