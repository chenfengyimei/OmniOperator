"""W05.2 模型建档、探测与切换的浏览器验收：没有可克隆模型也能建档、探测明确回执、切换回读逐字一致。

模型面板支持从当前配置克隆建档（名称、模型 ID、Base URL、凭据引用）；
「探测模型」用所存配置发起一次最小真实调用，成功显回复内容，凭据未登记
或模型不可用时实例明确拒绝（409），页面如实显示拒绝而非静默成功；
切换默认模型后实例设置回读逐字一致。编辑保存撞修订冲突（409）时对话框
不关、草稿保留，重开时还原输入等核对后再保存。

静态 ``/ui/`` 只演示界面；真实建档必须用隔离实例验。
"""

from __future__ import annotations

import json
import time

from playwright.sync_api import expect

from test_workweb_ui import configure_fixture_model, workweb_server  # noqa: F401 - fixtures


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def _get_json(page, url, headers, tries=8):
    """读取类 GET 带重试：本机 readonly flake（实例与测试实例争抢 SQLite）会间歇性 503。"""
    response = None
    for _ in range(tries):
        response = page.request.get(url, headers=headers)
        if response.status == 200:
            return response.json()
        time.sleep(0.3)
    return response.json()


def _connect(page, origin, token):
    page.goto(f"{origin}/workweb/")
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#owner-token").fill(token)
    page.locator("#connect").click()
    expect(page.locator("#connection-status")).to_have_text("已连接实例")
    # 连接成功后设置对话框会自动关闭；模型区在其中，需要重新打开。
    page.get_by_role("button", name="设置", exact=True).click()


def _open_model_section(page):
    expect(page.locator("#model-section")).to_be_visible()
    # 模型列表加载完成：状态行不再显示「正在读取」。
    expect(page.locator("#model-status")).not_to_contain_text("正在读取", timeout=15000)


def test_first_model_profile_create_probe_and_switch_roundtrip(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        api_headers = _headers(token)
        configure_fixture_model(page, origin, token)
        _connect(page, origin, token)
        _open_model_section(page)
        default_id = page.locator("#model-select").input_value()

        page.locator("#new-model").click()
        dialog = page.locator("#model-dialog")
        expect(dialog).to_be_visible()
        page.locator("#model-name").fill("备用模型")
        page.locator("#model-identifier").fill("fixture")
        page.locator("#model-cred-ref").fill("")
        page.locator("#model-create").click()
        expect(dialog).to_be_hidden()
        expect(page.locator("#model-status")).to_contain_text("已创建「备用模型」")

        # 新档案 API 回读逐字一致：模型 ID、凭据引用为空、凭据未登记也能建档。
        items = _get_json(page, f"{origin}/api/v1/agents", api_headers)["items"]
        agent_id = items[0]["id"]
        configs = _get_json(
            page, f"{origin}/api/v1/agents/{agent_id}/configurations?kind=model", api_headers
        )["items"]
        created = [row for row in configs if row["name"] == "备用模型"]
        assert len(created) == 1
        created_id = created[0]["id"]
        assert created_id != default_id
        profile = _get_json(
            page, f"{origin}/api/v1/agents/{agent_id}/configurations/{created_id}", api_headers
        )
        assert profile["value"]["model"] == "fixture"
        assert profile["value"]["credential_ref"] == ""
        assert profile["value"]["base_url"] == ""

        # 探测已保存配置：fixture 模型在线，回执显真实回复内容。
        page.locator("#model-select").select_option(created_id)
        page.locator("#probe-model").click()
        expect(page.locator("#model-status")).to_contain_text("探测成功", timeout=20000)
        # fixture 模型（LocalModel）的最小调用回复。
        expect(page.locator("#model-status")).to_contain_text("verified reply")

        # 切换默认模型：实例设置回读逐字一致，页面回显同步。
        page.locator("#switch-model").click()
        expect(page.locator("#model-status")).to_contain_text("已切换", timeout=15000)
        settings = _get_json(
            page, f"{origin}/api/v1/agents/{agent_id}/settings", api_headers
        )
        assert settings["value"]["model_profile_id"] == created_id
        assert page.locator("#model-select").input_value() == created_id

        # 切回默认模型，同样逐字一致。
        page.locator("#model-select").select_option(default_id)
        page.locator("#switch-model").click()
        expect(page.locator("#model-status")).to_contain_text("已切换", timeout=15000)
        settings = _get_json(
            page, f"{origin}/api/v1/agents/{agent_id}/settings", api_headers
        )
        assert settings["value"]["model_profile_id"] == default_id
    finally:
        context.close()


def test_probe_refusal_path_and_credential_reference_registration(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        api_headers = _headers(token)
        configure_fixture_model(page, origin, token)
        _connect(page, origin, token)
        _open_model_section(page)

        # 带凭据引用建档：保存时引用由实例自动登记（占位），凭证本身在 W05.3 登记。
        page.locator("#new-model").click()
        dialog = page.locator("#model-dialog")
        expect(dialog).to_be_visible()
        page.locator("#model-name").fill("带凭据模型")
        page.locator("#model-identifier").fill("fixture")
        page.locator("#model-cred-ref").fill("ui-test-key")
        page.locator("#model-create").click()
        expect(dialog).to_be_hidden()
        expect(page.locator("#model-status")).to_contain_text("已创建「带凭据模型」")

        items = _get_json(page, f"{origin}/api/v1/agents", api_headers)["items"]
        agent_id = items[0]["id"]
        configs = _get_json(
            page, f"{origin}/api/v1/agents/{agent_id}/configurations?kind=model", api_headers
        )["items"]
        created = [row for row in configs if row["name"] == "带凭据模型"]
        assert len(created) == 1
        profile = _get_json(
            page, f"{origin}/api/v1/agents/{agent_id}/configurations/{created[0]['id']}", api_headers
        )
        assert profile["value"]["credential_ref"] == "ui-test-key"

        # 保存配置即登记引用：凭据列表里出现这条引用（授权生命周期归 W05.3）。
        credentials = _get_json(page, f"{origin}/api/v1/credentials", api_headers)["items"]
        assert any(row.get("reference") == "ui-test-key" for row in credentials), credentials

        # 实例拒绝探测（409，如模型未启用或凭据未授权）时，页面如实显示拒绝而非静默成功。
        def refuse(route):
            route.fulfill(
                status=409, content_type="application/json",
                body=json.dumps({"detail": "Model is not ready: credential_unregistered"}),
            )

        page.route("**/probe", refuse)
        page.locator("#model-select").select_option(created[0]["id"])
        page.locator("#probe-model").click()
        expect(page.locator("#model-status")).to_contain_text("探测被拒绝", timeout=20000)
        # 拒绝回执不冒充成功。
        assert "探测成功" not in page.locator("#model-status").text_content()
    finally:
        context.close()


def test_model_edit_conflict_keeps_draft_until_rechecked(ui_browser, workweb_server):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        api_headers = _headers(token)
        configure_fixture_model(page, origin, token)
        _connect(page, origin, token)
        _open_model_section(page)
        default_id = page.locator("#model-select").input_value()

        # 先建一个可编辑的备用模型。
        page.locator("#new-model").click()
        dialog = page.locator("#model-dialog")
        expect(dialog).to_be_visible()
        page.locator("#model-name").fill("备用模型")
        page.locator("#model-identifier").fill("fixture")
        page.locator("#model-create").click()
        expect(dialog).to_be_hidden()

        items = _get_json(page, f"{origin}/api/v1/agents", api_headers)["items"]
        agent_id = items[0]["id"]
        configs = _get_json(
            page, f"{origin}/api/v1/agents/{agent_id}/configurations?kind=model", api_headers
        )["items"]
        created = [row for row in configs if row["name"] == "备用模型"]
        assert len(created) == 1
        profile_id = created[0]["id"]

        # 编辑并填入本地草稿；另一路抢先保存推进修订号。
        page.locator("#model-select").select_option(profile_id)
        page.locator("#edit-model").click()
        expect(dialog).to_be_visible()
        expect(page.locator("#model-name")).to_have_value("备用模型", timeout=10000)
        page.locator("#model-name").fill("冲突草稿")
        page.locator("#model-cred-ref").fill("ui-draft-ref")
        record = _get_json(
            page, f"{origin}/api/v1/agents/{agent_id}/configurations/{profile_id}", api_headers
        )
        response = page.request.put(
            f"{origin}/api/v1/agents/{agent_id}/configurations/{profile_id}",
            headers=api_headers,
            data={
                "name": "远端新名",
                "enabled": True,
                "revision": record["revision"],
                "value": record["value"],
            },
        )
        assert response.ok, response.text()

        page.locator("#model-create").click()
        # 409：对话框不关、输入框草稿原样保留。
        expect(page.locator("#model-dialog-status")).to_contain_text("已在其他地方更新", timeout=15000)
        assert dialog.evaluate("d => d.open") is True
        assert page.locator("#model-name").input_value() == "冲突草稿"
        assert page.locator("#model-cred-ref").input_value() == "ui-draft-ref"

        # 关闭后重开：远端新值载入，本地草稿整组还原，提示未保存原因。
        page.locator("#model-dialog-cancel").click()
        expect(dialog).to_be_hidden()
        page.locator("#edit-model").click()
        expect(dialog).to_be_visible()
        expect(page.locator("#model-name")).to_have_value("冲突草稿", timeout=10000)
        expect(page.locator("#model-cred-ref")).to_have_value("ui-draft-ref")
        expect(page.locator("#model-dialog-status")).to_contain_text("上次修改没保存成功")

        # 核对后再保存：成功且 API 回读逐字一致。
        page.locator("#model-create").click()
        expect(dialog).to_be_hidden()
        final = _get_json(
            page, f"{origin}/api/v1/agents/{agent_id}/configurations/{profile_id}", api_headers
        )
        assert final["name"] == "冲突草稿"
        assert final["value"]["credential_ref"] == "ui-draft-ref"
        expect(page.locator("#model-status")).to_contain_text("已保存")
    finally:
        context.close()
