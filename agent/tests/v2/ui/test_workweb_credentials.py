"""W05.3 凭据登记／轮换／核查的浏览器验收：登记引用、写入密钥、未知结果核查与删除。

凭据区在实例连接面板：登记引用（允许未来尝试使用，不读密钥）、写入/轮换
密钥值（输入先清空、成功后确认记录）、凭据存储不可用时操作结果未知——
引用进入「待人工核查」，核查表单自动展开，提交结论与依据后恢复或撤销；
删除用绑定引用的原生确认对话框。所有状态只代表所有者授权，不证明密钥或账号有效。

静态 ``/ui/`` 只演示界面；真实凭据生命周期必须用隔离实例验。
"""

from __future__ import annotations

import runpy
import socket
import threading
import time

import pytest
import uvicorn
from omni_test_support.paths import REPOSITORY_ROOT
from omni_test_support.v2.credentials import Backend
from omni_test_support.v2.http import LocalModel
from playwright.sync_api import expect

from omni.composition.http import http_app


@pytest.fixture
def credential_server(tmp_path):
    backend = Backend()
    app = http_app(tmp_path, model=LocalModel(), credential_backend=backend)
    dev = runpy.run_path(str(REPOSITORY_ROOT / "WorkWeb/dev.py"))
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
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 120
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            assert server.started, "credential server did not start"
            token = (tmp_path / "run/owner.token").read_text(encoding="utf-8").strip()
            yield origin, token, backend
        finally:
            server.should_exit = True
            thread.join(15)


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def _connect(page, origin, token):
    page.goto(f"{origin}/workweb/")
    page.get_by_role("button", name="设置", exact=True).click()
    page.locator("#owner-token").fill(token)
    page.locator("#connect").click()
    expect(page.locator("#connection-status")).to_have_text("已连接实例")
    page.get_by_role("button", name="设置", exact=True).click()
    expect(page.locator("#credential-section")).to_be_visible()


def test_register_reference_store_secret_and_list_state(credential_server, ui_browser):
    origin, token, backend = credential_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        _connect(page, origin, token)
        expect(page.locator("#credential-select")).to_contain_text("选择凭据引用")

        # 登记引用：允许未来尝试使用，不读取密钥。
        page.locator("#credential-ref-input").fill("ui-test-key")
        page.locator("#credential-register").click()
        expect(page.locator("#credential-status")).to_contain_text("已登记「ui-test-key」")
        expect(page.locator("#credential-select")).to_contain_text("ui-test-key · 允许尝试使用", timeout=60000)
        # 登记动作不写密钥。
        assert "ui-test-key" not in backend.values

        # 写入密钥值：输入先清空，成功后确认记录；backend 实际收到值。
        page.locator("#credential-ref-input").fill("ui-test-key")
        page.locator("#credential-secret").fill("sk-credential-canary-7f3a")
        page.locator("#credential-save").click()
        expect(page.locator("#credential-status")).to_contain_text("凭据修改已完成并记录", timeout=60000)
        assert backend.values["ui-test-key"] == "sk-credential-canary-7f3a"
        expect(page.locator("#credential-secret")).to_have_value("")

        # 密钥值不出现在任何页面存储或 DOM。
        dump = page.evaluate("JSON.stringify({...localStorage}) + JSON.stringify({...sessionStorage})")
        assert "sk-credential-canary" not in dump
        assert "sk-credential-canary" not in page.content()
    finally:
        context.close()


def test_unknown_result_requires_explicit_review_before_reuse(credential_server, ui_browser):
    origin, token, backend = credential_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        _connect(page, origin, token)

        page.locator("#credential-ref-input").fill("ui-test-key")
        page.locator("#credential-register").click()
        expect(page.locator("#credential-status")).to_contain_text("已登记「ui-test-key」")
        page.locator("#credential-select").select_option(label="ui-test-key · 允许尝试使用")
        # 详情加载完成的稳定标志：tech 行（修订/代次/指纹）只有详情加载会写入。
        expect(page.locator("#credential-tech")).to_contain_text("修订", timeout=60000)

        # 凭据存储不可用：写入结果未知，引用进入「待人工核查」，核查表单自动展开。
        backend.failure = True
        page.locator("#credential-secret").fill("sk-unknown-outcome-9c2d")
        page.locator("#credential-save").click()
        expect(page.locator("#credential-select")).to_contain_text("待人工核查", timeout=60000)
        expect(page.locator("#credential-review-wrap")).to_be_visible()
        expect(page.locator("#credential-review-wrap")).to_have_attribute("open", "", timeout=60000)

        backend.failure = False
        # 核查：结论 + 必填依据；提交后引用回到可用状态，历史显示核查记录。
        page.locator("#credential-decision").select_option("allow_current")
        page.locator("#credential-evidence").fill("已在隔离存储核对该引用的实际状态")
        page.locator("#credential-review-submit").click()
        expect(page.locator("#credential-status")).to_contain_text("核查完成", timeout=60000)
        expect(page.locator("#credential-select")).to_contain_text("允许尝试使用", timeout=60000)
        expect(page.locator("#credential-state")).to_contain_text("只代表所有者授权")
    finally:
        context.close()


def test_delete_revokes_future_use_with_explicit_confirmation(credential_server, ui_browser):
    origin, token, backend = credential_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        _connect(page, origin, token)

        page.locator("#credential-ref-input").fill("ui-test-key")
        page.locator("#credential-register").click()
        expect(page.locator("#credential-status")).to_contain_text("已登记「ui-test-key」")
        # register 成功后引用输入框被清空；再次写入需重填引用名或从列表选择。
        page.locator("#credential-ref-input").fill("ui-test-key")
        page.locator("#credential-secret").fill("sk-delete-canary-4e8b")
        page.locator("#credential-save").click()
        expect(page.locator("#credential-status")).to_contain_text("凭据修改已完成并记录", timeout=60000)
        assert backend.values["ui-test-key"] == "sk-delete-canary-4e8b"

        # 删除确认绑定引用，默认焦点在取消，取消不能派发删除。
        page.locator("#credential-select").select_option(label="ui-test-key · 允许尝试使用")
        page.locator("#credential-delete").click()
        expect(page.locator("#credential-delete-dialog")).to_be_visible()
        expect(page.locator("#credential-delete-cancel")).to_be_focused()
        page.locator("#credential-delete-cancel").click()
        assert backend.values["ui-test-key"] == "sk-delete-canary-4e8b"
        page.locator("#credential-delete").click()
        expect(page.locator("#credential-delete-name")).to_have_text("ui-test-key")
        page.locator("#credential-delete-confirm").click()
        expect(page.locator("#credential-status")).to_contain_text("凭据已删除，未来使用已撤销", timeout=60000)
        assert "ui-test-key" not in backend.values
    finally:
        context.close()


@pytest.fixture
def credential_page(credential_server, ui_browser):
    origin, token, backend = credential_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        ids = {}
        for reference in ("audit/a", "audit/b"):
            response = page.request.post(
                origin + "/api/v1/credentials/register",
                headers=_headers(token),
                data={"reference": reference},
            )
            assert response.ok, response.text()
            ids[reference] = response.json()["id"]
            backend.values[reference] = reference + "-original"
        _connect(page, origin, token)
        expect(page.locator("#credential-save")).to_be_enabled()
        yield page, origin, token, backend, ids
    finally:
        context.close()


def _select_detail(page, identity):
    with page.expect_response(lambda response: response.url.split("?")[0].endswith("/credentials/" + identity)):
        page.locator("#credential-select").select_option(identity)
    expect(page.locator("#credential-tech")).to_contain_text("修订")
    expect(page.locator("#credential-delete")).to_be_enabled()


def test_failed_new_detail_never_rotates_previous_reference(credential_page):
    page, _origin, _token, backend, ids = credential_page
    _select_detail(page, ids["audit/a"])
    page.route("**/api/v1/credentials/" + ids["audit/b"], lambda route: route.abort())
    page.locator("#credential-select").select_option(ids["audit/b"])
    expect(page.locator("#credential-status")).to_contain_text("暂时无法读取")
    page.locator("#credential-secret").fill("isolated-value-for-b")
    page.locator("#credential-save").click()
    expect(page.locator("#credential-status")).to_contain_text("凭据修改已完成并记录")
    assert backend.values["audit/a"] == "audit/a-original"
    assert backend.values["audit/b"] == "isolated-value-for-b"


def test_late_detail_and_history_never_override_current_selection(credential_page):
    page, origin, token, backend, ids = credential_page
    held = []
    page.route("**/api/v1/credentials/" + ids["audit/a"], lambda route: held.append(route))
    page.locator("#credential-select").select_option(ids["audit/a"])
    expect(page.locator("#credential-state")).to_contain_text("正在读取")
    _select_detail(page, ids["audit/b"])
    assert len(held) == 1
    response = page.request.get(origin + "/api/v1/credentials/" + ids["audit/a"], headers=_headers(token))
    with page.expect_response(lambda result: result.url.split("?")[0].endswith("/credentials/" + ids["audit/a"])):
        held[0].fulfill(response=response)
    page.locator("#credential-secret").fill("b-after-late-a")
    page.locator("#credential-save").click()
    expect(page.locator("#credential-status")).to_contain_text("凭据修改已完成并记录")
    assert backend.values["audit/a"] == "audit/a-original"
    assert backend.values["audit/b"] == "b-after-late-a"
    assert page.locator("#credential-select").input_value() == ids["audit/b"]


def test_empty_selection_clears_authority_and_cannot_mutate_old_reference(credential_page):
    page, _origin, _token, backend, ids = credential_page
    _select_detail(page, ids["audit/a"])
    page.locator("#credential-select").select_option("")
    expect(page.locator("#credential-tech")).to_have_text("")
    expect(page.locator("#credential-delete")).to_be_hidden()
    page.locator("#credential-secret").fill("not-a-secret")
    page.locator("#credential-save").click()
    expect(page.locator("#credential-status")).to_contain_text("先填写引用名称")
    assert backend.values["audit/a"] == "audit/a-original"


def test_delete_confirmation_invalidated_on_target_change(credential_page):
    page, _origin, _token, backend, ids = credential_page
    _select_detail(page, ids["audit/a"])
    page.locator("#credential-delete").click()
    expect(page.locator("#credential-delete-dialog")).to_be_visible()
    # 模拟可访问性/程序化选择变更；普通指针被原生 modal 遮挡。
    page.locator("#credential-select").evaluate(
        "(select, value) => { select.value = value; select.dispatchEvent(new Event('change')); }",
        ids["audit/b"],
    )
    expect(page.locator("#credential-delete-dialog")).not_to_be_visible()
    expect(page.locator("#credential-tech")).to_contain_text("修订")
    page.locator("#credential-delete").click()
    expect(page.locator("#credential-delete-name")).to_have_text("audit/b")
    page.locator("#credential-delete-cancel").click()
    assert "audit/a" in backend.values and "audit/b" in backend.values
    assert "delete" not in backend.events


def test_register_revoked_reference_reports_actual_authority(credential_page):
    page, origin, token, _backend, _ids = credential_page
    assert page.request.delete(
        origin + "/api/v1/credentials", headers=_headers(token), params={"reference": "audit/a"}
    ).ok
    page.locator("#credential-ref-input").fill("audit/a")
    page.locator("#credential-register").click()
    expect(page.locator("#credential-status")).to_contain_text("已撤销使用")
    assert "允许未来尝试使用" not in page.locator("#credential-status").inner_text()


def test_rotation_updates_list_detail_and_operation_history(credential_page):
    page, origin, token, _backend, ids = credential_page
    assert page.request.delete(
        origin + "/api/v1/credentials", headers=_headers(token), params={"reference": "audit/a"}
    ).ok
    page.locator("#credential-refresh").click()
    expect(page.locator("#credential-select")).to_contain_text("已撤销使用")
    _select_detail(page, ids["audit/a"])
    page.locator("#credential-secret").fill("reactivated")
    page.locator("#credential-save").click()
    expect(page.locator("#credential-status")).to_contain_text("凭据修改已完成并记录")
    expect(page.locator("#credential-select option:checked")).to_contain_text("允许尝试使用")
    expect(page.locator("#credential-state")).to_contain_text("允许尝试使用")
    expect(page.locator("#credential-history")).to_contain_text("操作 set")


def test_credentials_can_load_next_page_and_mutate_selected_reference(credential_page):
    page, origin, token, backend, _ids = credential_page
    for index in range(103):
        response = page.request.post(
            origin + "/api/v1/credentials/register",
            headers=_headers(token),
            data={"reference": f"audit/page-{index:03}"},
        )
        assert response.ok
    page.locator("#credential-refresh").click()
    expect(page.locator("#credential-select option")).to_have_count(101)
    first = page.request.get(origin + "/api/v1/credentials", headers=_headers(token)).json()
    second = page.request.get(
        origin + "/api/v1/credentials", headers=_headers(token), params={"after": first["next_after"]}
    ).json()
    target = second["items"][0]
    page.locator("#credential-more").click()
    expect(page.locator("#credential-select option")).to_have_count(106)
    expect(page.locator("#credential-more")).to_be_hidden()
    _select_detail(page, target["id"])
    page.locator("#credential-secret").fill("second-page-value")
    page.locator("#credential-save").click()
    expect(page.locator("#credential-status")).to_contain_text("凭据修改已完成并记录")
    assert backend.values[target["reference"]] == "second-page-value"
    assert page.locator("#credential-select").input_value() == target["id"]


@pytest.mark.parametrize("decision, state", [("allow_current", "ready"), ("revoke", "revoked")])
def test_review_uses_fresh_snapshot_and_preserves_unknown_operation(credential_page, decision, state):
    page, origin, token, backend, ids = credential_page
    _select_detail(page, ids["audit/a"])
    backend.failure = True
    page.locator("#credential-secret").fill("unknown-canary")
    page.locator("#credential-save").click()
    expect(page.locator("#credential-state")).to_contain_text("待人工核查")
    backend.failure = False
    page.locator("#credential-decision").select_option(decision)
    page.locator("#credential-evidence").fill("checked isolated backend")
    page.locator("#credential-review-submit").click()
    expect(page.locator("#credential-status")).to_contain_text(
        "核查完成" if decision == "allow_current" else "已撤销未来使用"
    )
    actual = page.request.get(origin + "/api/v1/credentials/" + ids["audit/a"], headers=_headers(token)).json()
    assert actual["state"] == state
    history = page.request.get(
        origin + "/api/v1/credentials/" + ids["audit/a"] + "/operations", headers=_headers(token)
    ).json()
    assert history["items"][0]["state"] == "unknown"


def test_disconnect_clears_credential_secret_detail_and_pending_confirmation(credential_page):
    page, _origin, _token, backend, ids = credential_page
    _select_detail(page, ids["audit/a"])
    page.locator("#credential-secret").fill("unsent-private-value")
    page.locator("#credential-delete").click()
    page.locator("#credential-delete-dialog").dispatch_event("cancel")
    page.locator("#disconnect").click()
    page.get_by_role("button", name="设置", exact=True).click()
    expect(page.locator("#credential-section")).to_be_hidden()
    expect(page.locator("#credential-secret")).to_have_value("")
    expect(page.locator("#credential-tech")).to_have_text("")
    assert "delete" not in backend.events


def test_credential_operations_history_loads_second_page_without_replaying_writes(credential_page):
    page, origin, token, backend, ids = credential_page
    for index in range(51):
        response = page.request.put(
            origin + "/api/v1/credentials",
            headers=_headers(token),
            params={"reference": "audit/a"},
            data={"value": f"isolated-history-{index}"},
        )
        assert response.ok
    _select_detail(page, ids["audit/a"])
    expect(page.locator("#credential-operations-more")).to_be_visible()
    expect(page.locator("#credential-history")).to_contain_text("操作 set")
    page.locator("#credential-operations-more").click()
    expect(page.locator("#credential-operations-more")).to_be_hidden()
    assert page.locator("#credential-history").inner_text().count("操作 set") == 51
    assert backend.events.count("set") == 51


def test_stale_review_snapshot_is_refused_and_refreshes_without_duplicate_review(credential_page):
    page, origin, token, backend, ids = credential_page
    _select_detail(page, ids["audit/a"])
    backend.failure = True
    page.locator("#credential-secret").fill("review-conflict-value")
    page.locator("#credential-save").click()
    expect(page.locator("#credential-state")).to_contain_text("待人工核查")
    backend.failure = False
    row = page.request.get(origin + "/api/v1/credentials/" + ids["audit/a"], headers=_headers(token)).json()
    response = page.request.post(
        origin + "/api/v1/credentials/" + ids["audit/a"] + "/review",
        headers=_headers(token),
        data={
            **{key: row[key] for key in ("revision", "authority_epoch", "fingerprint", "policy")},
            "decision": "allow_current",
            "evidence": "independent review",
        },
    )
    assert response.ok
    page.locator("#credential-decision").select_option("revoke")
    page.locator("#credential-evidence").fill("stale review must not apply")
    page.locator("#credential-review-submit").click()
    expect(page.locator("#credential-status")).to_contain_text("核查已被拒绝")
    actual = page.request.get(origin + "/api/v1/credentials/" + ids["audit/a"], headers=_headers(token)).json()
    assert actual["state"] == "ready"
    history = page.request.get(
        origin + "/api/v1/credentials/" + ids["audit/a"] + "/reviews", headers=_headers(token)
    ).json()
    assert len(history["items"]) == 1


def test_delete_dialog_wraps_long_reference_and_keeps_cancel_reachable(credential_server, ui_browser):
    origin, token, backend = credential_server
    context = ui_browser.new_context(viewport={"width": 390, "height": 844})
    try:
        page = context.new_page()
        reference = "fixture/" + "x" * 180
        result = page.request.post(
            origin + "/api/v1/credentials/register", headers=_headers(token), data={"reference": reference}
        )
        assert result.ok
        _connect(page, origin, token)
        _select_detail(page, result.json()["id"])
        page.locator("#credential-delete").click()
        expect(page.locator("#credential-delete-cancel")).to_be_focused()
        assert page.locator("#credential-delete-dialog").evaluate("dialog => dialog.scrollWidth <= dialog.clientWidth")
        page.keyboard.press("Escape")
        expect(page.locator("#credential-delete")).to_be_focused()
        assert "delete" not in backend.events
    finally:
        context.close()
