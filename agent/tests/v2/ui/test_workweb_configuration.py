"""W05.5 owner configuration flows use isolated HTTP and never connect external adapters."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from playwright.sync_api import expect
from test_workweb_ui import workweb_server as workweb_server


def headers(token):
    return {"Authorization": "Bearer " + token}


def get(page, url, token):
    response = page.request.get(url, headers=headers(token))
    assert response.ok, response.text()
    return response.json()


def create(page, base, token, kind, name, value=None, enabled=False):
    response = page.request.post(
        base + "/configurations",
        headers=headers(token),
        data={"kind": kind, "name": name, "enabled": enabled, "value": value or {}},
    )
    assert response.status == 201, response.text()
    return response.json()


def connect(page, origin, token):
    page.goto(origin + "/workweb/")
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#owner-token").fill(token)
    page.locator("#connect").click()
    expect(page.locator("#connection-status")).to_have_text("已连接实例")


def directory_page(page, identity="settings.channels"):
    page.locator("#open-directory").click()
    page.locator('[data-feature="' + identity + '"]').click()
    page.locator(".directory-destination button").click()
    expect(page.locator("#work-title")).to_have_text("配置与运行设置")
    expect(page.locator("#configuration-fields")).to_be_enabled()


@pytest.fixture
def configuration_page(workweb_server, ui_browser):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agent = get(page, origin + "/api/v1/agents", token)["items"][0]["id"]
        connect(page, origin, token)
        directory_page(page)
        yield page, origin, token, origin + "/api/v1/agents/" + agent
    finally:
        context.close()


@pytest.mark.parametrize("width", [1440, 390])
def test_channel_template_preview_create_edit_and_reopen(workweb_server, ui_browser, width):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": width, "height": 900})
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        agent = get(page, origin + "/api/v1/agents", token)["items"][0]["id"]
        base = origin + "/api/v1/agents/" + agent
        connect(page, origin, token)
        directory_page(page)
        expect(page.locator("#configuration-status")).to_contain_text("新配置模板")
        page.locator("#configuration-name").fill("测试渠道 🦊")
        page.locator("#cfg-channel-driver").select_option("bilibili")
        page.locator("#cfg-channel-endpoint").fill("https://fixture.example.test/service")
        page.locator("#cfg-channel-account").fill("账号 甲")
        page.locator("#cfg-channel-credential_ref").fill("fixture/channel")
        page.locator("#configuration-enabled").check()
        page.locator("#configuration-preview").click()
        expect(page.locator("#configuration-status")).to_contain_text("尚未保存、应用或连接")
        assert get(page, base + "/configurations?kind=channel", token)["items"] == []
        page.locator("#configuration-save").click()
        expect(page.locator("#configuration-status")).to_contain_text("配置已保存，修订 1")
        identity = page.locator("#configuration-select").input_value()
        row = get(page, base + "/configurations/" + identity, token)
        assert row["value"] == {
            "driver": "bilibili",
            "endpoint": "https://fixture.example.test/service",
            "account": "账号 甲",
            "credential_ref": "fixture/channel",
        }
        page.locator("#cfg-channel-account").fill("账号 乙")
        page.locator("#configuration-save").click()
        expect(page.locator("#configuration-status")).to_contain_text("配置已保存，修订 2")
        page.locator("#configuration-diagnose").click()
        expect(page.locator("#configuration-diagnosis")).to_contain_text("不代表适配器已连接")
        page.locator("#configuration-history-button").click()
        expect(page.locator("#configuration-history article")).to_have_count(2)
        page.reload()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        directory_page(page)
        page.locator("#configuration-select").select_option(identity)
        expect(page.locator("#configuration-name")).to_have_value("测试渠道 🦊")
        expect(page.locator("#cfg-channel-account")).to_have_value("账号 乙")
        assert get(page, base + "/configurations/" + identity, token)["value"]["credential_ref"] == "fixture/channel"
        assert not errors
    finally:
        context.close()


def test_mcp_stdio_arguments_and_remote_configuration_stay_passive(configuration_page):
    page, _origin, token, base = configuration_page
    page.locator("#configuration-kind").select_option("mcp")
    expect(page.locator("#configuration-fields")).to_be_enabled()
    page.locator("#configuration-name").fill("本机 MCP")
    page.locator("#cfg-mcp-command").fill("fixture-program")
    for value in ("", "argument with spaces", "--public-option"):
        page.get_by_role("button", name="添加参数", exact=True).click()
        page.locator("#cfg-mcp-arguments input").last.fill(value)
    page.locator("#configuration-save").click()
    expect(page.locator("#configuration-status")).to_contain_text("配置已保存")
    identity = page.locator("#configuration-select").input_value()
    row = get(page, base + "/configurations/" + identity, token)
    assert row["value"]["arguments"] == ["", "argument with spaces", "--public-option"]
    page.locator("#configuration-new").click()
    expect(page.locator("#configuration-name")).to_have_value("")
    page.locator("#configuration-name").fill("远端 MCP")
    page.locator("#cfg-mcp-transport").select_option("streamable_http")
    page.locator("#cfg-mcp-endpoint").fill("https://mcp.example.test/service")
    page.locator("#cfg-mcp-auth_mode").select_option("bearer")
    page.locator("#cfg-mcp-credential_ref").fill("fixture/mcp")
    page.locator("#configuration-enabled").check()
    page.locator("#configuration-save").click()
    expect(page.locator("#configuration-status")).to_contain_text("配置已保存")
    remote = get(page, base + "/configurations/" + page.locator("#configuration-select").input_value(), token)
    assert remote["value"] == {
        "transport": "streamable_http",
        "endpoint": "https://mcp.example.test/service",
        "command": "",
        "arguments": [],
        "auth_mode": "bearer",
        "credential_ref": "fixture/mcp",
    }
    page.locator("#configuration-diagnose").click()
    expect(page.locator("#configuration-diagnosis")).to_contain_text("adapter_not_connected")


def test_preset_apply_only_fills_draft_then_settings_roundtrip(configuration_page, tmp_path_factory):
    page, _origin, token, base = configuration_page
    before = get(page, base + "/settings", token)
    page.locator("#configuration-kind").select_option("preset")
    expect(page.locator("#configuration-fields")).to_be_enabled()
    page.locator("#configuration-name").fill("语气预设")
    page.locator("#cfg-preset-content").fill("温柔而直接 <img src=x onerror=alert(1)>")
    page.locator("#configuration-enabled").check()
    page.locator("#configuration-save").click()
    expect(page.locator("#configuration-status")).to_contain_text("配置已保存")
    page.locator("#configuration-apply-preset").click()
    expect(page.locator("#runtime-status")).to_contain_text("预设仅填入")
    assert get(page, base + "/settings", token) == before
    workspace = tmp_path_factory.mktemp("configured-workspace")
    page.locator("#runtime-workspace").fill(str(workspace))
    page.locator("#runtime-daily_budget_micro").fill("750000")
    page.locator("#runtime-call_reservation_micro").fill("100")
    page.locator("#runtime-max_steps").fill("7")
    page.locator("#runtime-approval_mode").select_option("auto")
    with page.expect_response(
        lambda response: response.url == base + "/settings" and response.request.method == "PUT"
    ) as written:
        page.locator("#runtime-save").click()
        page.locator("#configuration-confirm-accept").click()
    assert written.value.ok, json.dumps(
        {"status": written.value.status, "request": written.value.request.post_data_json}, ensure_ascii=True
    )
    expect(page.locator("#runtime-status")).to_contain_text("运行设置已保存并回读")
    after = get(page, base + "/settings", token)
    assert after["value"] == {
        **before["value"],
        "persona": "温柔而直接 <img src=x onerror=alert(1)>",
        "workspace": str(workspace),
        "daily_budget_micro": 750000,
        "call_reservation_micro": 100,
        "max_steps": 7,
        "approval_mode": "auto",
    }
    page.locator("#runtime-history-button").click()
    expect(page.locator("#runtime-history article")).to_have_count(2)
    assert page.locator("#runtime-history img").count() == 0


def test_configuration_409_preserves_draft_and_requires_explicit_reload(configuration_page):
    page, _origin, token, base = configuration_page
    row = create(page, base, token, "channel", "初始", {"account": "before"})
    page.locator("#configuration-refresh").click()
    expect(page.locator("#configuration-fields")).to_be_enabled()
    page.locator("#configuration-select").select_option(row["id"])
    expect(page.locator("#configuration-name")).to_have_value("初始")
    page.locator("#configuration-name").fill("本地草稿")
    response = page.request.put(
        base + "/configurations/" + row["id"],
        headers=headers(token),
        data={
            "name": "远端更新",
            "enabled": False,
            "revision": row["revision"],
            "value": {**row["value"], "account": "new-account"},
        },
    )
    assert response.ok
    page.locator("#configuration-save").click()
    expect(page.locator("#configuration-status")).to_contain_text("草稿仍保留")
    expect(page.locator("#configuration-name")).to_have_value("本地草稿")
    expect(page.locator("#configuration-save")).to_be_disabled()
    page.locator("#configuration-reload").click()
    expect(page.locator("#configuration-confirm-cancel")).to_be_focused()
    page.locator("#configuration-confirm-cancel").click()
    expect(page.locator("#configuration-name")).to_have_value("本地草稿")
    page.locator("#configuration-reload").click()
    page.locator("#configuration-confirm-accept").click()
    expect(page.locator("#configuration-name")).to_have_value("远端更新")
    expect(page.locator("#cfg-channel-account")).to_have_value("new-account")


def test_archive_confirmation_and_archived_revision_history(configuration_page):
    page, _origin, token, base = configuration_page
    row = create(page, base, token, "channel", "可归档", {"account": "kept-history"})
    page.locator("#configuration-refresh").click()
    expect(page.locator("#configuration-fields")).to_be_enabled()
    page.locator("#configuration-select").select_option(row["id"])
    expect(page.locator("#configuration-name")).to_have_value("可归档")
    page.locator("#configuration-archive").click()
    page.locator("#configuration-confirm-cancel").click()
    expect(page.locator("#configuration-archive")).to_be_focused()
    assert get(page, base + "/configurations/" + row["id"], token)["name"] == "可归档"
    page.locator("#configuration-archive").click()
    page.locator("#configuration-confirm-accept").click()
    expect(page.locator("#configuration-status")).to_contain_text("配置已归档")
    expect(page.locator("#configuration-save")).to_be_disabled()
    assert page.request.get(base + "/configurations/" + row["id"], headers=headers(token)).status == 410
    page.locator("#configuration-history-button").click()
    expect(page.locator("#configuration-history")).to_contain_text("kept-history")


def test_export_import_preview_never_creates_until_explicit_save(configuration_page):
    page, _origin, token, base = configuration_page
    row = create(page, base, token, "channel", "导出源", {"account": "exported"})
    page.locator("#configuration-refresh").click()
    expect(page.locator("#configuration-fields")).to_be_enabled()
    page.locator("#configuration-select").select_option(row["id"])
    expect(page.locator("#configuration-name")).to_have_value("导出源")
    with page.expect_download() as download:
        page.locator("#configuration-export").click()
    document = json.loads(Path(download.value.path()).read_text(encoding="utf-8"))
    assert set(document) == {"schema", "kind", "name", "enabled", "value"}
    document["name"] = "导入副本"
    page.locator(".configuration-import summary").click()
    page.locator("#configuration-file").set_input_files(
        {
            "name": "fixture.json",
            "mimeType": "application/json",
            "buffer": json.dumps(document).encode(),
        }
    )
    page.locator("#configuration-import").click()
    expect(page.locator("#configuration-status")).to_contain_text("仅生成草稿")
    expect(page.locator("#configuration-name")).to_have_value("导入副本")
    assert len(get(page, base + "/configurations?kind=channel", token)["items"]) == 1
    page.locator("#configuration-save").click()
    expect(page.locator("#configuration-status")).to_contain_text("配置已保存")
    assert len(get(page, base + "/configurations?kind=channel", token)["items"]) == 2


def test_pending_create_disables_controls_and_never_double_submits(configuration_page):
    page, _origin, token, base = configuration_page
    pending = []
    page.route(
        "**/configurations",
        lambda route: pending.append(route) if route.request.method == "POST" else route.continue_(),
    )
    page.locator("#configuration-name").fill("只建一次")
    page.locator("#configuration-save").click()
    expect(page.locator("#configuration-save")).to_be_disabled()
    page.locator("#configuration-form").dispatch_event("submit")
    assert len(pending) == 1
    pending[0].continue_()
    expect(page.locator("#configuration-status")).to_contain_text("配置已保存")
    assert len(get(page, base + "/configurations?kind=channel", token)["items"]) == 1


def test_runtime_conflict_keeps_original_snapshot_and_permission_change_needs_confirmation(configuration_page):
    page, _origin, token, base = configuration_page
    before = get(page, base + "/settings", token)
    page.locator("#runtime-tab").click()
    page.locator("#runtime-persona").fill("local persona draft")
    response = page.request.put(
        base + "/settings",
        headers=headers(token),
        data={
            "revision": before["revision"],
            "value": {**before["value"], "max_steps": 8},
        },
    )
    assert response.ok
    page.locator("#runtime-save").click()
    expect(page.locator("#runtime-status")).to_contain_text("草稿及原修订保留")
    expect(page.locator("#runtime-persona")).to_have_value("local persona draft")
    expect(page.locator("#runtime-save")).to_be_disabled()
    page.locator("#runtime-reload").click()
    page.locator("#configuration-confirm-accept").click()
    expect(page.locator("#runtime-max_steps")).to_have_value("8")
    page.locator("#runtime-disabled_tools").fill("write\nbrowser_click")
    page.locator("#runtime-save").click()
    expect(page.locator("#configuration-confirm-cancel")).to_be_focused()
    page.locator("#configuration-confirm-cancel").click()
    assert get(page, base + "/settings", token)["value"]["disabled_tools"] == []
    page.locator("#runtime-save").click()
    page.locator("#configuration-confirm-accept").click()
    expect(page.locator("#runtime-status")).to_contain_text("运行设置已保存并回读")
    assert get(page, base + "/settings", token)["value"]["disabled_tools"] == ["browser_click", "write"]


def test_configuration_uncertain_write_is_not_replayed_after_edit_or_navigation(configuration_page):
    page, _origin, _token, _base = configuration_page
    writes = []

    def unavailable(route):
        if route.request.method == "POST":
            writes.append(route.request.post_data_json)
            route.fulfill(status=503, json={"error": "fixture unavailable"})
        else:
            route.continue_()

    page.route("**/configurations", unavailable)
    page.locator("#configuration-name").fill("uncertain draft")
    page.locator("#configuration-save").click()
    expect(page.locator("#configuration-status")).to_contain_text("保存结果未确认")
    page.locator("#configuration-name").fill("edited uncertain draft")
    expect(page.locator("#configuration-save")).to_be_disabled()
    expect(page.locator("#configuration-status")).to_contain_text("结果未确认")
    page.locator("#open-directory").click()
    directory_page(page)
    expect(page.locator("#configuration-name")).to_have_value("edited uncertain draft")
    expect(page.locator("#configuration-save")).to_be_disabled()
    assert len(writes) == 1


def test_acknowledged_settings_with_failed_readback_keeps_new_revision(configuration_page):
    page, _origin, token, base = configuration_page
    state = {"writes": 0, "failed_readback": False}

    def settings(route):
        if route.request.method == "PUT":
            state["writes"] += 1
            response = route.fetch()
            state["failed_readback"] = True
            route.fulfill(response=response)
        elif state["failed_readback"]:
            route.fulfill(status=503, json={"error": "fixture readback unavailable"})
        else:
            route.continue_()

    page.route("**/settings", settings)
    page.locator("#runtime-tab").click()
    page.locator("#runtime-max_steps").fill("11")
    page.locator("#runtime-save").click()
    expect(page.locator("#runtime-status")).to_contain_text("已保存，但回读未完成")
    assert state["writes"] == 1
    page.unroute("**/settings", settings)
    # The next explicit edit must use the acknowledged revision, without a
    # stale-snapshot 409 or an implicit replay of the preceding write.
    page.locator("#runtime-max_steps").fill("12")
    page.locator("#runtime-save").click()
    expect(page.locator("#runtime-status")).to_contain_text("运行设置已保存并回读")
    assert get(page, base + "/settings", token)["value"]["max_steps"] == 12


def test_pending_create_keeps_ownership_across_agent_switches(workweb_server, ui_browser):
    origin, token = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        first = get(page, origin + "/api/v1/agents", token)["items"][0]["id"]
        response = page.request.post(origin + "/api/v1/agents", headers=headers(token), data={"name": "second space"})
        assert response.ok
        second = response.json()["id"]
        connect(page, origin, token)
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#agent-select").select_option(first)
        expect(page.locator("#agent-select")).to_be_enabled()
        page.locator("#close-settings").click()
        directory_page(page)
        pending = []
        page.route(
            "**/configurations",
            lambda route: pending.append(route) if route.request.method == "POST" else route.continue_(),
        )
        page.locator("#configuration-name").fill("first space only")
        page.locator("#configuration-save").click()
        expect(page.locator("#configuration-save")).to_be_disabled()

        def switch(identity):
            page.get_by_role("button", name="设置", exact=True).click()
            page.locator("#agent-select").select_option(identity)
            expect(page.locator("#agent-select")).to_be_enabled()
            page.locator("#close-settings").click()
            # Return via the real directory. It is legal to read the new view
            # while its old write is still in flight, but not to submit again.
            page.locator("#open-directory").click()
            page.locator('[data-feature="settings.channels"]').click()
            page.locator(".directory-destination button").click()

        switch(second)
        expect(page.locator("#configuration-fields")).to_be_enabled()
        expect(page.locator("#configuration-name")).to_have_value("")
        switch(first)
        expect(page.locator("#configuration-status")).to_contain_text("草稿保留")
        expect(page.locator("#configuration-save")).to_be_disabled()
        page.locator("#configuration-form").dispatch_event("submit")
        assert len(pending) == 1
        assert pending[0].request.url == origin + "/api/v1/agents/" + first + "/configurations"
        with page.expect_response(
            lambda response: response.request.method == "POST" and response.url.endswith("/configurations")
        ) as completed:
            pending[0].continue_()
        assert completed.value.status == 201, completed.value.text()
        saved = completed.value.json()
        expect(page.locator("#configuration-fields")).to_be_enabled()
        expect(page.locator("#configuration-select")).to_have_value(saved["id"])
        expect(page.locator("#configuration-name")).to_have_value("first space only")
        assert len(get(page, origin + "/api/v1/agents/" + first + "/configurations?kind=channel", token)["items"]) == 1
        assert get(page, origin + "/api/v1/agents/" + second + "/configurations?kind=channel", token)["items"] == []
    finally:
        context.close()


def test_real_configuration_and_revision_pagination(configuration_page):
    page, _origin, token, base = configuration_page
    items = [create(page, base, token, "channel", f"channel-{index:03}") for index in range(101)]
    first = get(page, base + "/configurations?kind=channel&limit=100", token)
    unseen = next(item for item in items if item["id"] not in {row["id"] for row in first["items"]})
    current = unseen
    for index in range(21):
        response = page.request.put(
            base + "/configurations/" + current["id"],
            headers=headers(token),
            data={
                "name": current["name"],
                "enabled": False,
                "revision": current["revision"],
                "value": {**current["value"], "account": f"history-{index}"},
            },
        )
        assert response.ok
        current = response.json()
    page.locator("#configuration-refresh").click()
    expect(page.locator("#configuration-more")).to_be_visible()
    page.locator("#configuration-more").click()
    expect(page.locator("#configuration-select option")).to_have_count(102)
    page.locator("#configuration-select").select_option(unseen["id"])
    expect(page.locator("#cfg-channel-account")).to_have_value("history-20")
    page.locator("#configuration-history-button").click()
    expect(page.locator("#configuration-history article")).to_have_count(20)
    page.locator("#configuration-history-more").click()
    expect(page.locator("#configuration-history article")).to_have_count(22)
    expect(page.locator("#configuration-history-more")).to_be_hidden()


def test_model_editor_preserves_advanced_fields_and_probe_is_explicit(configuration_page):
    page, _origin, token, base = configuration_page
    settings = get(page, base + "/settings", token)
    identity = settings["value"]["model_profile_id"]
    original = get(page, base + "/configurations/" + identity, token)
    value = {**original["value"], "model": "gpt-4o-mini", "extra_headers": {"X-Public-Label": "preserved"}}
    policy = {"protocol": "openai_low", "per_call_limit": 2, "run_budget": 8}
    response = page.request.put(
        base + "/configurations/" + identity,
        headers=headers(token),
        data={
            "name": "advanced model",
            "enabled": True,
            "revision": original["revision"],
            "value": value,
            "image_policy": policy,
        },
    )
    assert response.ok, response.text()
    page.locator("#configuration-kind").select_option("model")
    expect(page.locator("#configuration-fields")).to_be_enabled()
    page.locator("#configuration-select").select_option(identity)
    expect(page.locator("#configuration-name")).to_have_value("advanced model")
    probes = []
    page.on("request", lambda request: probes.append(request.url) if request.url.endswith("/probe") else None)
    page.locator("#configuration-name").fill("renamed advanced model")
    page.locator("#configuration-save").click()
    expect(page.locator("#configuration-status")).to_contain_text("配置已保存")
    saved = get(page, base + "/configurations/" + identity, token)
    assert saved["value"] == value
    assert {key: saved["image_policy"][key] for key in policy} == policy
    assert probes == []
    page.locator("#configuration-probe").click()
    expect(page.locator("#configuration-diagnosis")).to_contain_text("探测返回：")
    assert len(probes) == 1


def test_import_rejects_inline_credentials_without_creating_or_rendering(configuration_page):
    page, _origin, token, base = configuration_page
    page.locator(".configuration-import summary").click()
    document = {
        "schema": 1,
        "kind": "mcp",
        "name": "rejected fixture",
        "enabled": False,
        "value": {"command": "fixture-program", "arguments": ["--token=synthetic-private-value"]},
    }
    page.locator("#configuration-file").set_input_files(
        {
            "name": "fixture.json",
            "mimeType": "application/json",
            "buffer": json.dumps(document).encode(),
        }
    )
    page.locator("#configuration-import").click()
    expect(page.locator("#configuration-status")).to_contain_text("字段不符合配置合同")
    assert "synthetic-private-value" not in page.locator("body").inner_text()
    assert page.locator('input[value*="synthetic-private-value"]').count() == 0
    assert get(page, base + "/configurations?kind=mcp", token)["items"] == []


def test_duplicate_create_keeps_draft_and_allows_explicit_save_under_new_name(configuration_page):
    page, _origin, token, base = configuration_page
    create(page, base, token, "channel", "used name")
    page.locator("#configuration-name").fill("used name")
    page.locator("#cfg-channel-account").fill("draft account")
    page.locator("#configuration-save").click()
    expect(page.locator("#configuration-status")).to_contain_text("新配置未创建")
    expect(page.locator("#cfg-channel-account")).to_have_value("draft account")
    page.locator("#configuration-name").fill("new name")
    page.locator("#configuration-save").click()
    expect(page.locator("#configuration-status")).to_contain_text("配置已保存")
    assert len(get(page, base + "/configurations?kind=channel", token)["items"]) == 2


def test_credential_reference_native_validation_rejects_invalid_name_before_write(configuration_page):
    page, _origin, token, base = configuration_page
    writes = []
    page.on(
        "request",
        lambda request: (
            writes.append(request.url) if request.method == "POST" and request.url.endswith("/configurations") else None
        ),
    )
    page.locator("#configuration-name").fill("native validation")
    reference = page.locator("#cfg-channel-credential_ref")
    reference.fill("invalid reference with spaces")
    assert reference.evaluate("element => element.validity.patternMismatch")
    page.locator("#configuration-save").click()
    assert writes == []
    reference.fill("fixture/ref.name-1:sub")
    assert reference.evaluate("element => element.checkValidity()")
    page.locator("#configuration-save").click()
    expect(page.locator("#configuration-status")).to_contain_text("配置已保存")
    saved = get(page, base + "/configurations/" + page.locator("#configuration-select").input_value(), token)
    assert saved["value"]["credential_ref"] == "fixture/ref.name-1:sub"
    assert len(writes) == 1
