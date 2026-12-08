"""W05.4 路由、档位预留、预算、内核开关：编辑保存回读、409 草稿保留、停用模型拒绝。"""

from __future__ import annotations

import json
import time

from playwright.sync_api import expect
from test_workweb_ui import configure_fixture_model
from test_workweb_ui import workweb_server as workweb_server


def _headers(token):
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _get_json(page, url, token):
    headers = {"Authorization": f"Bearer {token}"}
    for _ in range(12):
        response = page.request.get(url, headers=headers)
        if response.status == 200:
            return response.json()
        time.sleep(0.5)
    raise AssertionError(f"GET {url} 持续返回 {response.status}")


def _create_model(page, origin, token, name):
    # 模型配置挂在 agent 下，先取 agent。
    agents = _get_json(page, f"{origin}/api/v1/agents", token)["items"]
    agent_id = agents[0]["id"]
    response = page.request.post(
        f"{origin}/api/v1/agents/{agent_id}/configurations",
        headers=_headers(token),
        data=json.dumps({"kind": "model", "name": name, "enabled": True, "value": {"model": "fixture-small"}}),
    )
    assert response.status == 201, response.text()
    return agent_id, response.json()


def _open_settings_and_routing(page, origin, token, revision=0):
    page.goto(f"{origin}/workweb/")
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#owner-token").fill(token)
    page.locator("#connect").click()
    expect(page.locator("#connection-status")).to_have_text("已连接实例")
    page.get_by_role("button", name="设置", exact=True).click()
    expect(page.locator("#routing-section")).to_be_visible()
    expect(page.locator("#routing-fields")).to_be_enabled(timeout=15000)
    expect(page.locator("#routing-status")).to_contain_text(f"已载入修订 {revision}")


def test_route_editor_edit_save_and_readback(workweb_server, ui_browser):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        agent_id, model = _create_model(page, origin, token, "备用小模型")

        _open_settings_and_routing(page, origin, token)

        page.locator("#route-chat-model").select_option(model["id"])
        page.locator("#route-chat-reserve").fill("321")
        expect(page.locator("#route-chat-reserve-usd")).to_contain_text("≈ $0.000321 美元")
        page.locator("#route-default").select_option("auto")
        page.locator("#kernel-safe_resume").check()
        page.locator("#kernel-fallback-1").select_option(model["id"])
        expect(page.locator("#routing-status")).to_contain_text("档位草稿尚未保存")

        # 关闭再打开设置：草稿按空间保留在内存里，回读逐字一致。
        page.locator("#close-settings").click()
        page.get_by_role("button", name="设置", exact=True).click()
        expect(page.locator("#routing-section")).to_be_visible()
        expect(page.locator("#routing-fields")).to_be_enabled(timeout=15000)
        expect(page.locator("#route-chat-model")).to_have_value(model["id"])
        expect(page.locator("#route-chat-reserve")).to_have_value("321")
        expect(page.locator("#kernel-safe_resume")).to_be_checked()
        expect(page.locator("#kernel-fallback-1")).to_have_value(model["id"])
        expect(page.locator("#routing-status")).to_contain_text("档位草稿尚未保存")

        page.locator("#routing-save").click()
        expect(page.locator("#routing-status")).to_contain_text("已保存，现在生效的是修订 1", timeout=15000)

        stored = _get_json(page, f"{origin}/api/v1/agents/{agent_id}/routing", token)
        assert stored["revision"] == 1
        assert stored["kernel"]["safe_resume"] is True
        assert stored["kernel"]["fallback_model_ids"] == [model["id"]]
        assert stored["chat_model_id"] == model["id"]
        assert stored["chat_reservation_micro"] == 321
        assert stored["default_mode"] == "auto"
        # 未触碰的字段保持原值（预算/内核开关都全量回读核对）。
        assert stored["retrieval_model_id"] is None
        assert stored["retrieval_reservation_micro"] is None
        assert stored["allow_escalation"] is True
    finally:
        context.close()


def test_route_save_conflict_keeps_draft_until_reload(workweb_server, ui_browser):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        agent_id, _model = _create_model(page, origin, token, "冲突小模型")

        _open_settings_and_routing(page, origin, token)

        # 在页面之外抢先保存一次：revision 0 -> 1。
        current = _get_json(page, f"{origin}/api/v1/agents/{agent_id}/routing", token)
        value = {
            key: current[key]
            for key in (
                "default_mode",
                "allow_escalation",
                "chat_model_id",
                "retrieval_model_id",
                "agent_model_id",
                "chat_reservation_micro",
                "retrieval_reservation_micro",
                "agent_reservation_micro",
            )
        }
        value["kernel"] = current["kernel"]
        preempt = page.request.put(
            f"{origin}/api/v1/agents/{agent_id}/routing",
            headers=_headers(token),
            data=json.dumps({"value": value, "revision": 0}),
        )
        assert preempt.status == 200, preempt.text()

        # 页面里改出一个本地草稿，然后保存撞 409。
        page.locator("#route-chat-reserve").fill("456")
        expect(page.locator("#routing-status")).to_contain_text("档位草稿尚未保存")
        page.locator("#routing-save").click()
        expect(page.locator("#routing-status")).to_contain_text("配置在别处已经更新", timeout=15000)
        expect(page.locator("#routing-status")).to_contain_text("草稿仍保留在表单里")
        expect(page.locator("#route-chat-reserve")).to_have_value("456")

        # 放弃草稿重新载入：回到服务端当前修订，本地改动清空。
        page.locator("#routing-reload").click()
        expect(page.locator("#routing-status")).to_contain_text("已载入修订 1", timeout=15000)
        expect(page.locator("#route-chat-reserve")).to_have_value("")
    finally:
        context.close()


def test_route_editor_reports_disabled_model_selection(workweb_server, ui_browser):
    origin, token = workweb_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        agent_id, model = _create_model(page, origin, token, "要停用的模型")

        # 服务端先把该模型设为聊天档，再把配置停用：策略仍引用着它。
        current = _get_json(page, f"{origin}/api/v1/agents/{agent_id}/routing", token)
        value = {
            key: current[key]
            for key in (
                "default_mode",
                "allow_escalation",
                "chat_model_id",
                "retrieval_model_id",
                "agent_model_id",
                "chat_reservation_micro",
                "retrieval_reservation_micro",
                "agent_reservation_micro",
            )
        }
        value["kernel"] = current["kernel"]
        value["chat_model_id"] = model["id"]
        saved = page.request.put(
            f"{origin}/api/v1/agents/{agent_id}/routing",
            headers=_headers(token),
            data=json.dumps({"value": value, "revision": 0}),
        )
        assert saved.status == 200, saved.text()
        disabled = page.request.put(
            f"{origin}/api/v1/agents/{agent_id}/configurations/{model['id']}",
            headers=_headers(token),
            data=json.dumps(
                {
                    "name": model["name"],
                    "enabled": False,
                    "revision": model["revision"],
                    "value": {"model": "fixture-small"},
                }
            ),
        )
        assert disabled.status == 200, disabled.text()

        _open_settings_and_routing(page, origin, token, revision=1)
        # 档位下拉显示停用后缀且该选项禁选；原引用仍回显，提示重新选择。
        expect(page.locator("#route-chat-model")).to_contain_text("停用")
        assert page.locator('#route-chat-model option[value="' + model["id"] + '"]').is_disabled()
        expect(page.locator("#route-chat-model")).to_contain_text("请重新选择")

        # 原样保存（引用停用模型）被服务端拒绝并如实显示。
        page.locator("#routing-save").click()
        expect(page.locator("#routing-status")).to_contain_text("档位或预算不符合要求", timeout=15000)
    finally:
        context.close()


def _save_external(page, origin, token, agent_id, patch):
    policy = _get_json(page, f"{origin}/api/v1/agents/{agent_id}/routing", token)
    value = {
        key: value
        for key, value in policy.items()
        if key
        in {
            "default_mode",
            "allow_escalation",
            "kernel",
            "chat_model_id",
            "retrieval_model_id",
            "agent_model_id",
            "chat_reservation_micro",
            "retrieval_reservation_micro",
            "agent_reservation_micro",
        }
    }
    value.update(patch)
    response = page.request.put(
        f"{origin}/api/v1/agents/{agent_id}/routing",
        headers=_headers(token),
        data=json.dumps({"value": value, "revision": policy["revision"]}),
    )
    assert response.ok, response.text()
    return response.json()


def test_clean_routing_snapshot_refreshes_after_external_change(workweb_server, ui_browser):
    origin, token = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        agent_id = _get_json(page, origin + "/api/v1/agents", token)["items"][0]["id"]
        _open_settings_and_routing(page, origin, token)
        page.locator("#close-settings").click()
        _save_external(page, origin, token, agent_id, {"chat_reservation_micro": 987})
        page.get_by_role("button", name="设置", exact=True).click()
        expect(page.locator("#routing-status")).to_contain_text("已载入修订 1")
        expect(page.locator("#route-chat-reserve")).to_have_value("987")
    finally:
        context.close()


def test_routing_controls_disable_and_one_save_owns_the_readback(workweb_server, ui_browser):
    origin, token = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        _open_settings_and_routing(page, origin, token)
        held = []
        page.route(
            "**/routing", lambda route: held.append(route) if route.request.method == "PUT" else route.continue_()
        )
        page.locator("#route-chat-reserve").fill("999")
        page.locator("#routing-save").click()
        expect(page.locator("#route-chat-reserve")).to_be_disabled()
        expect(page.locator("#routing-save")).to_be_disabled()
        page.locator("#routing-save").dispatch_event("click")
        assert len(held) == 1
        held[0].continue_()
        expect(page.locator("#routing-status")).to_contain_text("已保存，现在生效的是修订 1")
    finally:
        context.close()


def test_routing_initial_read_failure_keeps_save_disabled(workweb_server, ui_browser):
    origin, token = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        page.route("**/routing", lambda route: route.fulfill(status=503, json={"error": "unavailable"}))
        page.goto(origin + "/workweb/")
        page.get_by_role("button", name="设置", exact=True).click()
        page.locator("#owner-token").fill(token)
        page.locator("#connect").click()
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        page.get_by_role("button", name="设置", exact=True).click()
        expect(page.locator("#routing-status")).to_contain_text("暂时读不到路由配置")
        expect(page.locator("#routing-save")).to_be_disabled()
        expect(page.locator("#route-chat-reserve")).to_be_disabled()
        page.unroute("**/routing")
        page.locator("#routing-reload").click()
        expect(page.locator("#routing-status")).to_contain_text("已载入修订 0")
        expect(page.locator("#routing-save")).to_be_enabled()
    finally:
        context.close()


def test_successful_route_write_with_failed_readback_never_claims_write_failed(workweb_server, ui_browser):
    origin, token = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        _open_settings_and_routing(page, origin, token)
        state = {"put": 0, "readback": False}

        def route_policy(route):
            if route.request.method == "PUT":
                state["put"] += 1
                response = route.fetch()
                state["readback"] = True
                route.fulfill(response=response)
            elif state["readback"]:
                route.fulfill(status=503, json={"error": "readback unavailable"})
            else:
                route.continue_()

        page.route("**/routing", route_policy)
        page.locator("#route-chat-reserve").fill("654")
        page.locator("#routing-save").click()
        expect(page.locator("#routing-status")).to_contain_text("已保存修订 1，但回读未完成")
        assert state["put"] == 1
        page.unroute("**/routing")
        page.locator("#routing-reload").click()
        expect(page.locator("#routing-status")).to_contain_text("已载入修订 1")
        expect(page.locator("#route-chat-reserve")).to_have_value("654")
    finally:
        context.close()


def test_routing_model_choices_include_second_configuration_page(workweb_server, ui_browser):
    import uuid
    from urllib.parse import parse_qs, urlsplit

    origin, token = workweb_server
    context = ui_browser.new_context()
    try:
        page = context.new_page()
        configure_fixture_model(page, origin, token)
        models = [
            {
                "id": str(uuid.uuid5(uuid.NAMESPACE_URL, "fixture-model-" + str(index))),
                "kind": "model",
                "name": "fixture-model-" + str(index),
                "enabled": True,
                "revision": 1,
            }
            for index in range(201)
        ]
        pages = []

        def configs(route):
            query = parse_qs(urlsplit(route.request.url).query)
            after = query.get("after", [""])[0]
            pages.append(after)
            items = models[200:] if after else models[:200]
            route.fulfill(json={"items": items, "next_after": items[-1]["id"]})

        page.route("**/configurations?*", configs)
        _open_settings_and_routing(page, origin, token)
        expect(page.locator("#route-chat-model option")).to_have_count(202)
        assert models[199]["id"] in pages
        page.locator("#route-chat-model").select_option(models[200]["id"])
        expect(page.locator("#route-chat-model")).to_have_value(models[200]["id"])
    finally:
        context.close()
