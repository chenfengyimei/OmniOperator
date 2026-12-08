"""WorkWeb uses real device contracts with isolated ADB and desktop providers."""

import asyncio
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager

from omni_test_support.v2.android import SERIAL, fake_server
from omni_test_support.v2.v2_desktop_helpers import FixtureDesktopBackend
from playwright.sync_api import expect
from test_workweb_channels import configure_channel, configured_agent, enter, open_channel
from test_workweb_ui import LocalModel, _serve_workweb


@contextmanager
def isolated_adb():
    ready = Future()
    finish = threading.Event()

    async def run():
        async with fake_server() as endpoint:
            ready.set_result(endpoint)
            await asyncio.to_thread(finish.wait)

    with ThreadPoolExecutor(max_workers=1) as workers:
        worker = workers.submit(asyncio.run, run())
        try:
            yield ready.result(timeout=15)
        finally:
            finish.set()
            worker.result(timeout=15)


def open_session(page):
    page.locator("#draft").fill("为设备截图准备隔离会话")
    page.get_by_role("button", name="发送", exact=True).click()
    expect(page.locator("#thread-log .message-assistant")).to_contain_text("verified reply")


def test_device_empty_state_keeps_network_controls_unavailable(ui_browser, tmp_path):
    backend = FixtureDesktopBackend()
    backend.report["capabilities"][0]["available"] = False
    with _serve_workweb(tmp_path, LocalModel(), desktop_backend=backend) as server, ui_browser.new_context() as context:
        page = context.new_page()
        enter(page, server)
        open_channel(page, "android")
        expect(page.locator("#android-probe")).to_be_disabled()
        expect(page.locator("#android-capture")).to_be_disabled()
        expect(page.get_by_role("button", name="配置安卓通道")).to_be_visible()
        open_channel(page, "desktop")
        with page.expect_response(lambda item: item.url.endswith("/desktop") and item.request.method == "GET") as state:
            page.locator("#desktop-read-status").click()
        assert state.value.ok, state.value.text()
        expect(page.locator("#desktop-status")).to_contain_text("当前观察记录有 0 个窗口")
        expect(page.locator("#desktop-list")).to_be_disabled()
        page.locator("#desktop-probe").click()
        expect(page.locator("#desktop-summary")).to_contain_text("win32")
        expect(page.locator("#desktop-list")).to_be_disabled()
        assert all(name not in {"targets", "observe", "capture"} for name, _ in backend.calls)


def test_android_scope_capture_and_revoke_through_workweb(ui_browser, tmp_path):
    with (
        isolated_adb() as (device, port),
        _serve_workweb(tmp_path, LocalModel()) as server,
        ui_browser.new_context(viewport={"width": 390, "height": 844}) as context,
    ):
        page = context.new_page()
        base, headers = configured_agent(page, server)
        channel = configure_channel(
            page,
            base,
            headers,
            {
                "kind": "channel",
                "name": "隔离安卓设备",
                "enabled": True,
                "value": {"driver": "android", "endpoint": f"http://127.0.0.1:{port}", "account": SERIAL},
            },
        )
        enter(page, server)
        open_session(page)
        open_channel(page, "android")
        assert not device.services
        page.locator("#android-config").select_option(channel["id"])
        expect(page.locator("#android-probe")).to_be_disabled()
        page.locator("#android-consent").check()
        page.locator("#android-probe").click()
        page.locator("#android-grant").click()
        expect(page.locator("#android-device-reference")).to_contain_text(SERIAL)
        page.locator("#android-observe").click()
        expect(page.locator("#android-nodes")).to_contain_text("hello")
        expect(page.locator("#android-tree")).not_to_contain_text("private-password-value")
        page.locator("#android-capture").click()
        expect(page.locator("#android-image")).to_be_visible()
        page.wait_for_function("() => document.querySelector('#android-image').naturalWidth === 32")

        with page.expect_response(
            lambda item: "/android/observations/" in item.url and item.request.method == "DELETE"
        ):
            page.locator("#open-tools").click()
        expect(page.locator("#android-image")).to_be_hidden()
        expect(page.locator("#android-tree")).to_be_empty()
        open_channel(page, "android")
        page.locator("#android-observe").click()
        page.locator("#android-kind").select_option("append_ascii")
        page.locator("#android-text").fill("isolated input")
        page.locator("#android-action").click()
        expect(page.locator("#android-status")).to_contain_text("尚未执行")
        assert not device.writes
        page.locator("#android-revoke").click()
        expect(page.locator("#android-list")).to_contain_text("已撤销")
        expect(page.locator("#android-observe")).to_be_disabled()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_desktop_requires_explicit_observation_and_discards_old_view(ui_browser, tmp_path):
    backend = FixtureDesktopBackend()
    for entry in backend.report["capabilities"][:3]:
        entry.update(supported=True, installed=True, permission="granted", available=True, error_code=None)
    with _serve_workweb(tmp_path, LocalModel(), desktop_backend=backend) as server, ui_browser.new_context() as context:
        page = context.new_page()
        configured_agent(page, server)
        enter(page, server)
        open_session(page)
        open_channel(page, "desktop")
        page.locator("#desktop-probe").click()
        page.locator("#desktop-list").click()
        target = page.locator("#desktop-targets article")
        expect(target).to_have_count(1)
        assert all(name not in {"observe", "capture"} for name, _ in backend.calls)
        checked_calls = list(backend.calls)
        with page.expect_response(lambda item: item.url.endswith("/desktop") and item.request.method == "GET") as state:
            page.locator("#desktop-read-status").click()
        assert state.value.ok, state.value.text()
        expect(page.locator("#desktop-status")).to_contain_text("当前观察记录有 1 个窗口")
        assert backend.calls == checked_calls
        target.get_by_role("button", name="读取界面内容").click()
        expect(target).to_contain_text("fixture")
        with page.expect_response(lambda item: item.url.endswith("/desktop/capture")) as capture:
            target.get_by_role("button", name="截图保存至当前会话").click()
        assert capture.value.ok, capture.value.text()
        backend.match = False
        target.get_by_role("button", name="重新核验身份").click()
        expect(target).to_contain_text("身份已变化或窗口不可用")
        expect(target.get_by_role("button", name="读取界面内容")).to_have_count(0)
        with page.expect_response(lambda item: "/desktop/snapshot?" in item.url and item.request.method == "DELETE"):
            page.locator("#open-tools").click()
        expect(page.locator("#desktop-targets")).to_be_empty()
