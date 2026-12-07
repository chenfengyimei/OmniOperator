"""W23–W25：插件/MCP 参数草稿、快照漂移拦截与搜索/分页列表一致性。"""

from __future__ import annotations

from omni_test_support.v2.v2_extension_helpers import authorization, installation, plugin_source
from playwright.sync_api import expect
from test_workweb_extensions import extension_server as extension_server
from test_workweb_extensions import headers
from test_workweb_mcp import create_mcp_configuration
from test_workweb_mcp import mcp_server as mcp_server
from test_workweb_ui import configure_fixture_model
from test_workweb_ui import workweb_server as workweb_server


def open_tools(page):
    expect(page.locator("#connection-status")).to_have_text("已连接实例")
    page.locator("#dock-tools").click()
    expect(page.locator("#runtime-tools-dialog")).to_be_visible()


def find_tool(page, name):
    page.locator("#runtime-tools-search").fill(name)
    row = page.locator("#runtime-tools-list .runtime-tools-row").filter(has_text=name)
    expect(row).to_have_count(1, timeout=15000)
    return row


def install_and_authorize(page, origin, token, home):
    agent = page.request.get(origin + "/api/v1/agents", headers=headers(token)).json()["items"][0]["id"]
    base = origin + "/api/v1/agents/" + agent
    source = plugin_source(home / "plugin")
    installed = page.request.post(base + "/extensions", headers=headers(token), data=installation(source, key="w23-ui"))
    assert installed.status == 201, installed.text
    extension = installed.json()
    enabled = page.request.put(
        base + f"/extensions/{extension['id']}/authorization",
        headers=headers(token),
        data=authorization(extension),
    )
    assert enabled.status == 200, enabled.text
    return agent, base, extension


def test_extension_tool_parameters_generate_editable_draft(extension_server, ui_browser):
    origin, token, home = extension_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        configure_fixture_model(page, origin, token)
        agent, base, _ = install_and_authorize(page, origin, token, home)
        page.goto(origin + "/workweb/")

        open_tools(page)
        row = find_tool(page, "ext__fixture__echo")
        row.get_by_role("button", name="填写参数").click()
        form = page.locator("#runtime-tool-form-dialog")
        expect(form).to_be_visible()
        expect(page.locator("#runtime-tool-form-snapshot")).to_contain_text("插件快照已核对", timeout=15000)
        page.locator("#runtime-tool-form-fields .runtime-tool-control").fill("hello W23")
        page.locator("#runtime-tool-form-submit").click()
        expect(form).to_be_hidden()
        draft = page.locator("#draft").input_value()
        assert "ext__fixture__echo" in draft, draft
        assert '"value": "hello W23"' in draft, draft
        assert "不要改用其他工具" in draft, draft
        assert page.request.get(base + "/runs", headers=headers(token)).json()["items"] == []
        assert page.request.get(base + "/sessions", headers=headers(token)).json()["items"] == []
        assert not errors, errors
        del agent
    finally:
        context.close()


def test_confirmed_snapshot_drift_blocks_draft_before_write(extension_server, ui_browser):
    origin, token, home = extension_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        agent, _, extension = install_and_authorize(page, origin, token, home)
        entry = home / "cache/extensions" / agent / str(extension["package_sha256"]) / "plugin.py"
        entry.write_bytes(entry.read_bytes() + b"\n# ui drift fixture\n")
        page.goto(origin + "/workweb/")
        open_tools(page)
        row = find_tool(page, "ext__fixture__echo")
        row.get_by_role("button", name="填写参数").click()
        form = page.locator("#runtime-tool-form-dialog")
        expect(form).to_be_visible()
        expect(page.locator("#runtime-tool-form-snapshot")).to_contain_text("已确认快照漂移", timeout=15000)
        expect(page.locator("#runtime-tool-form-submit")).to_be_disabled()
        expect(page.locator("#draft")).to_have_value("")
    finally:
        context.close()


def test_mcp_tool_parameters_generate_editable_draft(mcp_server, ui_browser):
    origin, token, home = mcp_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        agent = page.request.get(origin + "/api/v1/agents", headers=headers(token)).json()["items"][0]["id"]
        base = origin + "/api/v1/agents/" + agent
        config = create_mcp_configuration(page, base, token, home, "alpha")
        connected = page.request.post(
            base + f"/mcp/servers/{config['id']}/connect",
            headers=headers(token),
            data={"revision": config["revision"]},
        )
        assert connected.status == 200 and connected.json()["connected"] is True, connected.text
        catalog = page.request.get(base + f"/mcp/servers/{config['id']}/catalog", headers=headers(token)).json()
        tool = catalog["items"][0]
        name = tool.get("exposed_name") or ("mcp__mcp-alpha__" + str(tool["name"]))
        authorized = page.request.put(
            base + f"/mcp/servers/{config['id']}/tools/{tool['tool_id']}/authorization",
            headers=headers(token),
            data={
                "catalog_fingerprint": catalog["catalog"]["fingerprint"],
                "read_only": True,
                "authorized": True,
                "evidence": "owner reviewed this inputSchema",
            },
        )
        assert authorized.status == 200, authorized.text
        page.goto(origin + "/workweb/")
        open_tools(page)
        row = find_tool(page, name)
        row.get_by_role("button", name="填写参数").click()
        form = page.locator("#runtime-tool-form-dialog")
        expect(form).to_be_visible()
        expect(page.locator("#runtime-tool-form-snapshot")).to_contain_text("不需要本地插件快照核对")
        page.locator("#runtime-tool-form-fields .runtime-tool-control").fill("notes")
        page.locator("#runtime-tool-form-submit").click()
        expect(form).to_be_hidden()
        draft = page.locator("#draft").input_value()
        assert name in draft and '"q": "notes"' in draft, draft
        assert page.request.get(base + "/runs", headers=headers(token)).json()["items"] == []
        assert not errors, errors
    finally:
        context.close()


def test_old_search_response_cannot_replace_new_list(workweb_server, ui_browser):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.goto(origin + "/workweb/")
        open_tools(page)
        stale = []

        def intercept(route):
            if "query=stale-w23" in route.request.url:
                stale.append(route)
            else:
                route.continue_()

        page.route("**/runtime-tools*", intercept)
        page.locator("#runtime-tools-search").fill("stale-w23")
        expect(page.locator("#runtime-tools-status")).to_contain_text("正在搜索可用工具")
        deadline = 0
        while not stale and deadline < 100:
            page.wait_for_timeout(50)
            deadline += 1
        assert stale, "the stale request was not captured"
        page.locator("#runtime-tools-search").fill("files_write")
        expect(page.locator("#runtime-tools-list")).to_contain_text("files_write", timeout=15000)
        stale[0].fulfill(
            json={
                "scope": {"available": True, "mode_requested": "default", "default_mode": "auto"},
                "notes": [],
                "items": [{"name": "STALE-TOOL-W23", "source": "builtin", "source_label": "内置"}],
                "next_cursor": None,
                "total": 1,
                "list_version": "stale",
            }
        )
        page.wait_for_timeout(300)
        expect(page.locator("#runtime-tools-list")).not_to_contain_text("STALE-TOOL-W23")
        assert "files_write" in page.locator("#runtime-tools-list").inner_text()
    finally:
        context.close()
