"""W05.3 凭据登记／轮换／核查的浏览器验收：登记引用、写入密钥、未知结果核查与删除。

凭据区在实例连接面板：登记引用（允许未来尝试使用，不读密钥）、写入/轮换
密钥值（输入先清空、成功后确认记录）、凭据存储不可用时操作结果未知——
引用进入「待人工核查」，核查表单自动展开，提交结论与依据后恢复或撤销；
删除用二次确认。所有状态只代表所有者授权，不证明密钥或账号有效。

静态 ``/ui/`` 只演示界面；真实凭据生命周期必须用隔离实例验。
"""

from __future__ import annotations

import runpy
import socket
import threading
import time

import pytest
import uvicorn
from omni_test_support.v2.credentials import Backend
from playwright.sync_api import expect

from omni.composition.http import http_app
from omni_test_support.v2.http import LocalModel
from omni_test_support.paths import REPOSITORY_ROOT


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
            deadline = time.monotonic() + 15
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


def _save_click_until(page, marker, attempts=8):
    """点击写入直到列表出现目标状态；busy 尾巴会静默忽略点击，真实用户会再点一次。"""
    for _ in range(attempts):
        page.locator("#credential-save").click()
        try:
            page.locator("#credential-select").locator(f"text={marker}").first.wait_for(timeout=1000)
            return
        except Exception:
            continue
    raise AssertionError(f"写入后列表始终未出现 {marker}")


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
        expect(page.locator("#credential-select")).to_contain_text("ui-test-key · 允许尝试使用", timeout=15000)
        # 登记动作不写密钥。
        assert "ui-test-key" not in backend.values

        # 写入密钥值：输入先清空，成功后确认记录；backend 实际收到值。
        page.locator("#credential-ref-input").fill("ui-test-key")
        page.locator("#credential-secret").fill("sk-credential-canary-7f3a")
        page.locator("#credential-save").click()
        expect(page.locator("#credential-status")).to_contain_text("凭据修改已完成并记录", timeout=15000)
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
        expect(page.locator("#credential-tech")).to_contain_text("修订", timeout=15000)
        page.wait_for_timeout(300)

        # 凭据存储不可用：写入结果未知，引用进入「待人工核查」，核查表单自动展开。
        backend.failure = True
        page.locator("#credential-secret").fill("sk-unknown-outcome-9c2d")
        page.locator("#credential-save").click()
        page.wait_for_timeout(400)
        print("S2A-STATUS:", repr(page.locator("#credential-status").text_content()))
        backend.failure = False
        expect(page.locator("#credential-select")).to_contain_text("待人工核查", timeout=20000)
        expect(page.locator("#credential-review-wrap")).to_be_visible()
        expect(page.locator("#credential-review-wrap")).to_have_attribute("open", "", timeout=15000)

        # 核查：结论 + 必填依据；提交后引用回到可用状态，历史显示核查记录。
        page.locator("#credential-decision").select_option("allow_current")
        page.locator("#credential-evidence").fill("已在隔离存储核对该引用的实际状态")
        page.locator("#credential-review-submit").click()
        expect(page.locator("#credential-status")).to_contain_text("核查完成", timeout=15000)
        expect(page.locator("#credential-select")).to_contain_text("允许尝试使用", timeout=15000)
        expect(page.locator("#credential-state")).to_contain_text("只代表所有者授权")
    finally:
        context.close()


def test_delete_revokes_future_use_with_double_confirm(credential_server, ui_browser):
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
        expect(page.locator("#credential-status")).to_contain_text("凭据修改已完成并记录", timeout=15000)
        assert backend.values["ui-test-key"] == "sk-delete-canary-4e8b"

        # 删除是危险动作：第一次点击只武装按钮，5 秒内再点才执行。
        page.locator("#credential-select").select_option(label="ui-test-key · 允许尝试使用")
        page.locator("#credential-delete").click()
        expect(page.locator("#credential-status")).to_contain_text("再点一次确认")
        expect(page.locator("#credential-delete")).to_have_text("确认删除？再点一次")
        page.locator("#credential-delete").click()
        expect(page.locator("#credential-status")).to_contain_text("凭据已删除，未来使用已撤销", timeout=15000)
        assert "ui-test-key" not in backend.values
    finally:
        context.close()
