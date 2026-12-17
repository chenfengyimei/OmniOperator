"""可信插件来源与本地市场登记（WorkWeb 工具与文件页可信插件区块，W09.3）。

五项覆盖：
1. 直接登记：来源目录经确认框登记 → 列表与详情回读（版本/修订/包与清单指纹/工具未授权），服务端 GET 详情一致。
2. 本地市场扫描与更新：扫描两个候选 → 登记其一 → 重扫显示「已是当前版本」与未登记；版本变化后重扫出现
   「更新插件」→ 以旧快照更新撞 409 → 列表重读后再更新成功。
3. 错误边界：不存在的市场路径 422；不存在的来源目录登记 503；重名登记 409 extension_name_conflict。
4.（W09.4）授权与停用生命周期：勾选工具经确认框授权并启用 → 停用 → 幂等停用（无新修订）→ 再授权；
   Esc 取消不改状态。
5.（W09.4）过期快照冲突：外部先授权/停用/更新 → UI 沿旧快照提交 409 → 详情重读后再提交成功。

插件包沿 V2 测试支撑 plugin_source（extension.json + 入口模块，从不执行）；市场目录为含各插件子目录的本地目录。
"""

from __future__ import annotations

import json
import socket
import runpy
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from omni_test_support.paths import REPOSITORY_ROOT
from omni_test_support.v2.http import LocalModel
from omni_test_support.v2.v2_extension_helpers import authorization, installation, plugin_source
from playwright.sync_api import expect

WORKWEB_DEV = REPOSITORY_ROOT / "WorkWeb/dev.py"


@pytest.fixture
def extension_server(tmp_path):
    """启动 WorkWeb 隔离实例（离线 fixture 模型，空插件库）。"""
    from omni.composition.http import http_app

    app = http_app(tmp_path, model=LocalModel())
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


def open_extensions(page):
    page.wait_for_function("() => !document.querySelector('[data-page=\"files\"]').disabled", timeout=60000)
    page.get_by_role("button", name="工具与文件", exact=True).click()
    expect(page.locator("#work-title")).to_have_text("工具与文件")
    expect(page.locator("#extension-section")).to_be_visible()


def register_via_api(page, base, token, source, extension_id=None, revision=0, key="api-seed"):
    return page.request.post(
        base + "/extensions",
        headers=headers(token),
        data=installation(source, key=key, extension_id=extension_id, revision=revision),
    )


def test_extension_register_and_detail_readback(extension_server, ui_browser):
    """来源目录经确认框登记 → 列表/详情回读；服务端详情一致；重名登记 409。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = extension_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        source = plugin_source(home / "plugin-fixture_a", identity="fixture_a", version="1")
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_extensions(page)
        expect(page.locator("#extension-status")).to_contain_text("还没有登记插件")
        # 确认框取消：不登记
        page.locator("#extension-source").fill(str(source))
        page.locator("#extension-install").click()
        expect(page.locator("#extension-action-dialog")).to_be_visible()
        expect(page.locator("#extension-action-copy")).to_contain_text("不执行任何代码")
        page.locator("#extension-action-cancel").click()
        expect(page.locator("#extension-action-dialog")).not_to_be_visible()
        assert page.request.get(base + "/extensions", headers=headers(token)).json()["items"] == []
        # 确认登记
        page.locator("#extension-install").click()
        page.locator("#extension-action-confirm").click()
        expect(page.locator("#extension-install-status")).to_contain_text("已登记「fixture_a 1」（修订 1）")
        expect(page.locator("#extension-install-status")).to_contain_text("工具尚未授权")
        expect(page.locator("#extension-select")).to_contain_text("fixture_a · 1 · 已停用")
        expect(page.locator("#extension-detail")).to_contain_text("fixture_a · 1 · 已停用 · 修订 1")
        expect(page.locator("#extension-detail")).to_contain_text("包 ")
        expect(page.locator("#extension-detail")).to_contain_text("清单 ")
        expect(page.locator("#extension-detail")).to_contain_text("工具 1 个：ext__fixture_a__echo（未授权）")
        detail = page.request.get(
            base
            + "/extensions/"
            + page.request.get(base + "/extensions", headers=headers(token)).json()["items"][0]["id"],
            headers=headers(token),
        ).json()
        assert detail["name"] == "fixture_a" and detail["version"] == "1", detail
        assert detail["revision"] == 1 and detail["state"] == "disabled", detail
        # 重名登记 → 409 extension_name_conflict 如实提示
        page.locator("#extension-source").fill(str(source))
        page.locator("#extension-install").click()
        page.locator("#extension-action-confirm").click()
        expect(page.locator("#extension-install-status")).to_contain_text("登记冲突（409）")
        expect(page.locator("#extension-detail")).to_contain_text("修订 1")
    finally:
        context.close()


def test_extension_market_scan_register_and_update(extension_server, ui_browser):
    """扫描两个候选 → 登记其一 → 重扫「已是当前版本」；版本变化后更新撞 409 → 重读后成功。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = extension_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        market = home / "market"
        plugin_source(market / "alpha", identity="alpha", version="1")
        plugin_source(market / "beta", identity="beta", version="3")
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_extensions(page)
        page.locator("#extension-market-source").fill(str(market))
        page.locator("#extension-market-scan").click()
        expect(page.locator("#extension-market-status")).to_contain_text("扫描到 2 个插件")
        expect(page.locator("#extension-candidates .extension-candidate")).to_have_count(2)
        expect(page.locator("#extension-candidates")).to_contain_text("alpha · 1")
        expect(page.locator("#extension-candidates")).to_contain_text("beta · 3")
        # 登记第一个候选（alpha）
        page.locator("#extension-candidates article").nth(0).get_by_role("button", name="登记插件").click()
        expect(page.locator("#extension-action-dialog")).to_be_visible()
        page.locator("#extension-action-confirm").click()
        expect(page.locator("#extension-install-status")).to_contain_text("已登记「alpha 1」（修订 1）")
        expect(page.locator("#extension-select")).to_contain_text("alpha · 1 · 已停用")
        # 重扫：alpha 已是当前版本（按钮禁用），beta 仍未登记
        page.locator("#extension-market-scan").click()
        expect(page.locator("#extension-candidates .extension-candidate")).to_have_count(2)
        current = page.locator("#extension-candidates article").nth(0).get_by_role("button")
        expect(current).to_have_text("已是当前版本")
        expect(current).to_be_disabled()
        expect(page.locator("#extension-candidates article").nth(1).get_by_role("button")).to_have_text("登记插件")
        listing = page.request.get(base + "/extensions", headers=headers(token)).json()["items"]
        alpha_id = next(row["id"] for row in listing if row["name"] == "alpha")
        # alpha 版本升到 2：重扫出现「更新插件」（此时候选快照为修订 1）
        manifest_path = market / "alpha" / "extension.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["version"] = "2"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        page.locator("#extension-market-scan").click()
        stale_button = page.locator("#extension-candidates article").nth(0).get_by_role("button", name="更新插件")
        expect(stale_button).to_be_visible()
        # 外部先把 alpha 更新到修订 2（真实更新路径）→ UI 沿用过期扫描快照提交撞 409 → 列表与详情重读
        page.request.post(
            base + "/extensions",
            headers=headers(token),
            data=installation(str(market / "alpha"), key="external-update", extension_id=alpha_id, revision=1),
        )
        stale_button.click()
        page.locator("#extension-action-confirm").click()
        expect(page.locator("#extension-install-status")).to_contain_text("登记冲突（409）")
        expect(page.locator("#extension-detail")).to_contain_text("alpha · 2 · 已停用 · 修订 2")
        # 重扫后 alpha 已是当前版本（v2 匹配）；再升 v3 走一次成功的更新
        page.locator("#extension-market-scan").click()
        expect(page.locator("#extension-candidates article").nth(0).get_by_role("button")).to_have_text("已是当前版本")
        manifest["version"] = "3"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        page.locator("#extension-market-scan").click()
        page.locator("#extension-candidates article").nth(0).get_by_role("button", name="更新插件").click()
        page.locator("#extension-action-confirm").click()
        expect(page.locator("#extension-install-status")).to_contain_text("已登记「alpha 3」（修订 3）")
        detail = page.request.get(base + "/extensions/" + alpha_id, headers=headers(token)).json()
        assert detail["version"] == "3" and detail["revision"] == 3, detail
    finally:
        context.close()


def test_extension_register_errors(extension_server, ui_browser):
    """不存在的市场路径 422；不存在的来源目录 503；均如实提示且不改状态。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = extension_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_extensions(page)
        # 市场路径不存在 → 422
        page.locator("#extension-market-source").fill(str(home / "absent-market"))
        page.locator("#extension-market-scan").click()
        expect(page.locator("#extension-market-status")).to_contain_text("请输入存在的绝对目录路径（422）")
        # 来源目录不存在 → 422（真实合同：不存在目录按非法来源拒绝，IO 错误才 503）
        page.locator("#extension-source").fill(str(home / "absent-plugin"))
        page.locator("#extension-install").click()
        page.locator("#extension-action-confirm").click()
        expect(page.locator("#extension-install-status")).to_contain_text("实例拒绝了这个来源（422）")
        expect(page.locator("#extension-status")).to_contain_text("还没有登记插件")
    finally:
        context.close()


def test_extension_authorize_and_disable_lifecycle(extension_server, ui_browser):
    """勾选工具授权并启用、停用、幂等停用、再授权；Esc 取消不改状态；服务端详情逐步回读。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = extension_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        source = plugin_source(home / "fixture_a", identity="fixture_a", version="1")
        first = register_via_api(page, base, token, source)
        assert first.status == 201, first.text()
        skill_id = first.json()["id"]
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_extensions(page)
        page.locator("#extension-select").select_option(skill_id)
        expect(page.locator("#extension-status")).to_contain_text("已读取「fixture_a」")
        # 工具勾选区出现；未勾选时授权按钮禁用
        expect(page.locator("#extension-tools")).to_be_visible()
        box = page.locator("#extension-tools input")
        expect(box).to_have_count(1)
        expect(page.locator("#extension-tools")).to_contain_text("ext__fixture_a__echo（未授权）")
        expect(page.locator("#extension-authorize")).to_be_disabled()
        # 确认框 Esc 取消：状态不变
        box.check()
        expect(page.locator("#extension-authorize")).to_be_enabled()
        page.locator("#extension-authorize").click()
        expect(page.locator("#extension-action-dialog")).to_be_visible()
        expect(page.locator("#extension-action-copy")).to_contain_text("授权即信任所选工具并停用旧授权")
        page.keyboard.press("Escape")
        expect(page.locator("#extension-action-dialog")).not_to_be_visible()
        row = page.request.get(base + "/extensions/" + skill_id, headers=headers(token)).json()
        assert row["state"] == "disabled" and row["revision"] == 1, (row["state"], row["revision"])
        # 授权并启用：绑定详情快照四件套
        page.locator("#extension-authorize").click()
        page.locator("#extension-action-confirm").click()
        expect(page.locator("#extension-status")).to_contain_text("已授权并启用「fixture_a」")
        expect(page.locator("#extension-select")).to_contain_text("fixture_a · 1 · 已启用")
        expect(page.locator("#extension-detail")).to_contain_text("已启用 · 修订 2")
        expect(page.locator("#extension-tools")).to_contain_text("（已授权）")
        after = page.request.get(base + "/extensions/" + skill_id, headers=headers(token)).json()
        assert after["state"] == "enabled" and after["revision"] == 2, after
        assert after["tools"][0]["granted"] is True, after["tools"]
        # 停用：撤销授权，修订推进到 3
        page.locator("#extension-disable").click()
        expect(page.locator("#extension-action-copy")).to_contain_text("停用即撤销全部工具授权")
        page.locator("#extension-action-confirm").click()
        expect(page.locator("#extension-status")).to_contain_text("已停用「fixture_a」")
        expect(page.locator("#extension-detail")).to_contain_text("已停用 · 修订 3")
        after = page.request.get(base + "/extensions/" + skill_id, headers=headers(token)).json()
        assert after["state"] == "disabled" and after["revision"] == 3, after
        assert after["tools"][0]["granted"] is False, after["tools"]
        # 幂等停用：不新增修订
        page.locator("#extension-disable").click()
        page.locator("#extension-action-confirm").click()
        expect(page.locator("#extension-status")).to_contain_text("已停用「fixture_a」")
        expect(page.locator("#extension-detail")).to_contain_text("已停用 · 修订 3")
        # 再授权恢复启用
        page.locator("#extension-tools input").check()
        page.locator("#extension-authorize").click()
        page.locator("#extension-action-confirm").click()
        expect(page.locator("#extension-detail")).to_contain_text("已启用 · 修订 4")
        after = page.request.get(base + "/extensions/" + skill_id, headers=headers(token)).json()
        assert after["state"] == "enabled" and after["revision"] == 4, after
    finally:
        context.close()


def test_extension_stale_snapshot_conflicts(extension_server, ui_browser):
    """外部先授权/停用/更新 → UI 沿旧快照提交 409 → 详情重读后再提交成功。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = extension_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        source = plugin_source(home / "fixture_a", identity="fixture_a", version="1")
        first = register_via_api(page, base, token, source)
        assert first.status == 201, first.text()
        ext_id = first.json()["id"]
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_extensions(page)
        page.locator("#extension-select").select_option(ext_id)
        expect(page.locator("#extension-status")).to_contain_text("已读取「fixture_a」")
        # 外部先授权（快照四件套合法）→ UI 勾选授权撞 409 → 详情重读为已启用
        detail = page.request.get(base + "/extensions/" + ext_id, headers=headers(token)).json()
        external = page.request.put(
            base + "/extensions/" + ext_id + "/authorization", headers=headers(token), data=authorization(detail)
        )
        assert external.status == 200, external.text()
        page.locator("#extension-tools input").check()
        page.locator("#extension-authorize").click()
        page.locator("#extension-action-confirm").click()
        expect(page.locator("#extension-status")).to_contain_text("授权冲突（409）")
        expect(page.locator("#extension-detail")).to_contain_text("已启用 · 修订 2")
        expect(page.locator("#extension-tools")).to_contain_text("（已授权）")
        # 外部再更新版本（修订 3）→ UI 停用撞 409 → 重读后停用成功
        manifest_path = source / "extension.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["version"] = "2"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        second = register_via_api(page, base, token, source, extension_id=ext_id, revision=2, key="external-update")
        assert second.status == 201, second.text()
        page.locator("#extension-disable").click()
        page.locator("#extension-action-confirm").click()
        expect(page.locator("#extension-status")).to_contain_text("停用冲突（409）")
        expect(page.locator("#extension-detail")).to_contain_text("修订 3")
        # 重读后插件已登记新版本（修订 3）；停用走幂等路径（不推进修订）
        page.locator("#extension-disable").click()
        page.locator("#extension-action-confirm").click()
        expect(page.locator("#extension-status")).to_contain_text("已停用「fixture_a」")
        expect(page.locator("#extension-detail")).to_contain_text("已停用 · 修订 3")
        after = page.request.get(base + "/extensions/" + ext_id, headers=headers(token)).json()
        assert after["state"] == "disabled" and after["revision"] == 3, after
    finally:
        context.close()


def seed_extension_actions(home, agent, count):
    """单事务种子动作流（accept_turn→claim→start→prepare→审批→执行→结算）。

    同一事务内完成，引擎看不到排队中间态，避免运行时引擎抢跑；不执行插件代码。
    第 0 个动作为 executing 并结算为已完成（applied，含两个产物元数据），其余为待审批。
    """
    import asyncio

    from omni.adapters.persistence.database import Database
    from omni.adapters.platform.runtime.paths import InstancePaths
    from omni.adapters.primitives import SystemClock, UUIDs
    from omni.domain.contracts import ActionResult, Effect, Outcome
    from omni_test_support.v2.extensions_migration import tool_spec

    paths = InstancePaths.resolve(home)
    db = Database(paths.database, SystemClock(), UUIDs(), objects_root=paths.objects)

    def make_action(unit, key, state):
        receipt = unit.accept_turn(agent, None, key, "Owner-approved plugin action", {})
        run_id = receipt["run_id"]
        claim = next(row for row in unit.claim_runs(1) if row["id"] == run_id)
        unit.start_claimed_run(agent, run_id, claim["claim_token"], claim["lease_fence"])
        unit.transition(agent, run_id, "running")
        row = unit.extension_run_tools(agent, run_id)[0]
        policy = unit.settings(agent)["policy_revision"]
        action = unit.prepare_action(agent, run_id, tool_spec(row), {}, policy)
        approval = next(row for row in unit.pending_approvals(agent) if row["action_id"] == action["id"])
        if state != "pending":
            unit.resolve_approval(agent, approval["id"], True, policy)
        if state == "executing":
            unit.authorize_action(agent, action["id"])
        return action["id"]

    async def run():
        def work(unit):
            ids = []
            for index in range(count):
                state = "executing" if index == 0 else "pending"
                ids.append(make_action(unit, "plugin-seed-" + f"{index:03d}", state))
            unit.settle_action(
                agent,
                ids[0],
                ActionResult(
                    Outcome.OK,
                    "已生成两份产物",
                    Effect.APPLIED,
                    data={
                        "artifacts": [
                            {"id": "11111111-1111-6111-8111-111111111111", "media_type": "text/markdown", "bytes": 512},
                            {"id": "22222222-2222-6222-8222-222222222222", "media_type": "image/png", "bytes": 2048},
                        ]
                    },
                ),
            )
            return ids

        return await db.write(work)

    # 主线程可能有运行中的事件循环（Playwright 同步 API），种子放独立线程执行。
    import threading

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
    thread.join(60)
    assert thread.is_alive() is False, "种子线程超时"
    if "error" in result:
        raise result["error"]
    return result["ids"]


def test_extension_actions_list_pagination_and_artifacts(extension_server, ui_browser):
    """调用记录列表：21 个动作两页读完（id 游标），产物元数据与状态/效果标签如实显示；切换插件清空。"""
    from test_workweb_ui import configure_fixture_model

    origin, token, home = extension_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        source = plugin_source(home / "fixture_a", identity="fixture_a", version="1")
        first = register_via_api(page, base, token, source)
        assert first.status == 201, first.text()
        ext_id = first.json()["id"]
        # 种子动作需要活的工具授权（accept_turn 捕获绑定）：经真实合同授权
        detail = page.request.get(base + "/extensions/" + ext_id, headers=headers(token)).json()
        authorized = page.request.put(
            base + "/extensions/" + ext_id + "/authorization", headers=headers(token), data=authorization(detail)
        )
        assert authorized.status == 200, authorized.text()
        seed_extension_actions(home, agent, 21)
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_extensions(page)
        # 列表异步加载；先等选项就位（失败时状态行有真实原因）
        expect(page.locator("#extension-select option")).to_have_count(2, timeout=60000)
        expect(page.locator("#extension-select option[value='" + ext_id + "']")).to_have_count(1, timeout=60000)
        page.locator("#extension-select").select_option(ext_id)
        expect(page.locator("#extension-status")).to_contain_text("已读取「fixture_a」")
        # 第一页 20 条（动作按 id 排序，不保证种子顺序）
        expect(page.locator("#extension-actions article")).to_have_count(20)
        expect(page.locator("#extension-actions article").first).to_contain_text("ext__fixture_a__echo")
        # 加载更多读完第二页（1 条），按钮隐藏
        page.locator("#extension-actions-more").click()
        expect(page.locator("#extension-actions article")).to_have_count(21)
        expect(page.locator("#extension-actions-more")).to_be_hidden()
        # 已结算动作：已完成/已生效 + 产物元数据；其余 20 个待审批
        settled = page.locator("#extension-actions article", has_text="已完成 · 已生效")
        expect(settled).to_have_count(1)
        expect(settled).to_contain_text("产物 2 个：text/markdown · 512 字节；image/png · 2048 字节")
        expect(page.locator("#extension-actions article", has_text="待审批 · 无副作用")).to_have_count(20)
        # 列表回读与服务端一致
        server_items = page.request.get(
            base + "/extensions/" + ext_id + "/actions?limit=50", headers=headers(token)
        ).json()["items"]
        assert len(server_items) == 21, len(server_items)
        ok_items = [item for item in server_items if item["state"] == "ok"]
        assert len(ok_items) == 1 and ok_items[0]["effect"] == "applied", ok_items
        assert [a["media_type"] for a in ok_items[0]["artifacts"]] == ["text/markdown", "image/png"], ok_items[0]
        # 切到空记录插件（再登记一个未调用的插件）→ 列表清空显示空文案
        second_source = plugin_source(home / "fixture_b", identity="fixture_b", version="1")
        second = register_via_api(page, base, token, second_source, key="api-seed-b")
        assert second.status == 201, second.text()
        # 页面打开后经 API 登记，需手动刷新列表才会出现
        page.locator("#extension-refresh").click()
        expect(page.locator("#extension-select option")).to_have_count(3, timeout=60000)
        page.locator("#extension-select").select_option(second.json()["id"])
        expect(page.locator("#extension-status")).to_contain_text("已读取「fixture_b」")
        expect(page.locator("#extension-actions")).to_contain_text("还没有调用记录")
        expect(page.locator("#extension-actions article")).to_have_count(0)
    finally:
        context.close()
