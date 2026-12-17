"""整理批次与记忆衰减（WorkWeb 工具与文件页长期记忆区块）。

三项覆盖：
1. 整理提案受理 → 候选就绪 → 应用合并 → 撤销恢复 → 第二批次取消的完整闭环（批次快照修订绑定）。
2. 候选被外部先决定后，页面旧快照提交返回冲突：确认框内如实提示，不换标识重发。
3. 衰减状态如实回读、执行后回读一致、当日重复执行 409 后显式强制重跑。
"""

from __future__ import annotations

import time

import pytest
from omni_test_support.v2.http import LocalModel
from playwright.sync_api import expect
from test_workweb_ui import _serve_workweb, configure_fixture_model


@pytest.fixture
def org_server(tmp_path):
    """与 workweb_server 相同的隔离实例；整理与衰减不需要本地向量。"""
    with _serve_workweb(tmp_path, LocalModel()) as value:
        yield value


def headers(token):
    return {"Authorization": "Bearer " + token}


def open_files(page):
    page.get_by_role("button", name="工具与文件", exact=True).click()
    expect(page.locator("#work-title")).to_have_text("工具与文件")
    expect(page.locator("#memory-section")).to_be_visible()


def seed_facts(page, base, token, contents):
    rows = []
    for content in contents:
        created = page.request.post(base + "/memory", headers=headers(token), data={"content": content})
        assert created.status == 201, created.text()
        rows.append(created.json())
    return rows


def propose_via_api(page, base, token, facts, key):
    proposed = page.request.post(
        base + "/memory/organizations",
        headers=headers(token),
        data={
            "key": key,
            "sources": [{"memory_id": row["id"], "revision": row["revision"]} for row in facts],
        },
    )
    assert proposed.status == 202, proposed.text()
    return proposed.json()


def wait_ready_api(page, base, token, batch_id, timeout_s=30):
    url = base + "/memory/organizations/" + batch_id
    deadline = time.monotonic() + timeout_s
    while True:
        batch = page.request.get(url, headers=headers(token)).json()
        if batch["state"] == "ready":
            return batch
        if batch["state"] in {"failed", "cancelled", "invalidated"}:
            raise AssertionError(f"batch ended {batch['state']}: {batch.get('error_code')}")
        if time.monotonic() >= deadline:
            raise AssertionError(f"batch not ready: {batch['state']}")
        time.sleep(0.1)


def wait_ready_ui(page):
    """批次受理后由维护循环异步准备候选；界面按「重读批次」回读，直到出现待决定候选。"""
    deadline = time.monotonic() + 180
    while True:
        page.locator("#organization-detail-refresh").click()
        try:
            expect(page.locator("#organization-detail")).to_contain_text("待逐条决定", timeout=800)
            return
        except AssertionError:
            if time.monotonic() >= deadline:
                raise


def test_organization_apply_undo_and_cancel(org_server, ui_browser):
    """提案 → 就绪 → 应用 → 撤销 → 第二批次取消：决定与取消都绑定详情快照。"""
    origin, token = org_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        content = "茶具需要每周保养一次"
        facts = seed_facts(page, base, token, [content, content, " separate 单独事实"])
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_files(page)
        # 勾选两条内容完全相同的事实（第三条不选）
        for fact in facts[:2]:
            page.get_by_role("checkbox", name=f"选择事实 {fact['id']}", exact=True).check()
        expect(page.locator("#organization-propose")).to_contain_text("已选 2 条")
        # 生成提案：批次受理后由维护循环异步准备；循环很快时首次回读可能已就绪（真实合同
        # 不保证「正在准备」窗口存在），两种状态都接受，最终必须出现待决定候选。
        page.locator("#organization-propose").click()
        try:
            expect(page.locator("#organization-detail")).to_contain_text("提案正在准备", timeout=1500)
        except AssertionError:
            pass
        wait_ready_ui(page)
        expect(page.locator("#organization-detail")).to_contain_text("pending")
        # 保留/重复按服务端来源排序分配，两条 id 都成对出现且角色如实标注
        detail_text = page.locator("#organization-detail").inner_text()
        assert all(fact["id"][:8] in detail_text for fact in facts[:2]), detail_text
        expect(page.locator("#organization-detail")).to_contain_text("保留 ")
        expect(page.locator("#organization-detail")).to_contain_text("重复 ")
        # 确认框默认取消；再开并确认应用
        page.locator("#organization-detail").get_by_role("button", name="应用合并", exact=True).click()
        expect(page.locator("#organization-decide-dialog")).to_be_visible()
        expect(page.locator("#organization-decide-copy")).to_contain_text("可随时撤销")
        page.locator("#organization-decide-cancel").click()
        expect(page.locator("#organization-decide-dialog")).not_to_be_visible()
        page.locator("#organization-detail").get_by_role("button", name="应用合并", exact=True).click()
        page.locator("#organization-decide-confirm").click()
        expect(page.locator("#organization-detail")).to_contain_text("applied")
        # 撤销恢复独立召回
        page.locator("#organization-detail").get_by_role("button", name="撤销合并", exact=True).click()
        page.locator("#organization-decide-confirm").click()
        expect(page.locator("#organization-detail")).to_contain_text("revoked")
        # 服务端回读一致
        detail = page.request.get(
            base + "/memory/organizations/" + _first_batch_id(page, base, token), headers=headers(token)
        ).json()
        assert detail["candidates"][0]["state"] == "revoked", detail
        # 第二批次走 API 创建，界面选中后取消（确认框先保留再取消）
        second = propose_via_api(page, base, token, facts[:2], "00000000-0000-4000-8000-00000000beef")
        assert second["state"] in {"queued", "ready"}, second
        page.locator("#organization-refresh").click()
        select = page.locator("#organization-batches")
        select.select_option(second["id"])
        expect(page.locator("#organization-detail")).to_contain_text(second["id"][:8])
        page.locator("#organization-cancel").click()
        expect(page.locator("#organization-cancel-dialog")).to_be_visible()
        expect(page.locator("#organization-cancel-copy")).to_contain_text("已应用的合并保留并可撤销")
        page.locator("#organization-cancel-keep").click()
        expect(page.locator("#organization-cancel-dialog")).not_to_be_visible()
        page.locator("#organization-cancel").click()
        page.locator("#organization-cancel-confirm").click()
        expect(page.locator("#organization-detail")).to_contain_text("已取消")
        after = page.request.get(base + "/memory/organizations/" + second["id"], headers=headers(token)).json()
        assert after["state"] == "cancelled", after
    finally:
        context.close()


def _first_batch_id(page, base, token):
    rows = page.request.get(base + "/memory/organizations?limit=20", headers=headers(token)).json()
    assert rows["items"], rows
    return rows["items"][0]["id"]


def test_organization_conflict_after_external_decision(org_server, ui_browser):
    """候选被外部先决定：页面旧快照提交返回冲突，确认框内提示重读核查。"""
    origin, token = org_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        content = "周报在每周五提交"
        facts = seed_facts(page, base, token, [content, content])
        batch = propose_via_api(page, base, token, facts, "00000000-0000-4000-8000-00000000c0ff")
        ready = wait_ready_api(page, base, token, batch["id"])
        candidate = ready["candidates"][0]
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_files(page)
        page.locator("#organization-refresh").click()
        page.locator("#organization-batches").select_option(batch["id"])
        expect(page.locator("#organization-detail")).to_contain_text("pending")
        # 外部用正确快照先应用（候选 revision 1→2）
        applied = page.request.post(
            base + "/memory/organizations/candidates/" + candidate["id"] + "/decision",
            headers=headers(token),
            data={
                "revision": candidate["revision"],
                "fingerprint": candidate["fingerprint"],
                "epoch": ready["history_epoch"],
                "decision": "apply",
            },
        )
        assert applied.status == 200, applied.text()
        # 页面旧快照决定 → 409 → 确认框内提示，不换标识重发
        page.locator("#organization-detail").get_by_role("button", name="应用合并", exact=True).click()
        page.locator("#organization-decide-confirm").click()
        expect(page.locator("#organization-decide-status")).to_contain_text("候选或来源已变化")
        expect(page.locator("#organization-decide-dialog")).to_be_visible()
        page.locator("#organization-decide-cancel").click()
        # 重读后旧快照不再提供决定按钮，状态如实显示
        page.locator("#organization-detail-refresh").click()
        expect(page.locator("#organization-detail")).to_contain_text("applied")
        expect(page.locator("#organization-detail").get_by_role("button", name="应用合并")).to_have_count(0)
    finally:
        context.close()


def test_decay_state_run_and_explicit_force(org_server, ui_browser):
    """衰减状态如实回读；当日重复执行 409 后强制重跑需显式点击。

    实例维护循环在 DECAY_DAILY_HOUR（4 点）后会对未衰减的 Agent 自动跑当日衰减，
    所以打开面板时可能已经衰减过：两种前提都按真实状态分支，最终都走 409+强制路径。
    """
    origin, token = org_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        seed_facts(page, base, token, ["书架第三层放诗集"])
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_files(page)
        state0 = page.request.get(base + "/memory/decay", headers=headers(token)).json()
        expect(page.locator("#decay-force")).to_be_hidden()
        if state0["last_decay_date"] is None:
            # 自动衰减还没跑：打开面板如实显示从未执行；手动执行后回读一致
            expect(page.locator("#decay-detail")).to_contain_text("从未执行衰减")
            page.locator("#decay-run").click()
            expect(page.locator("#decay-detail")).to_contain_text("上次衰减 ")
            expect(page.locator("#decay-detail")).to_contain_text("累计降级 0 条 · 累计遗忘 0 条")
            page.locator("#decay-run").click()
        else:
            # 自动衰减已跑过当日：界面如实显示日期；再次执行应 409
            expect(page.locator("#decay-detail")).to_contain_text(state0["last_decay_date"])
            page.locator("#decay-run").click()
        expect(page.locator("#decay-status")).to_contain_text("今天已执行过衰减")
        expect(page.locator("#decay-force")).to_be_visible()
        state1 = page.request.get(base + "/memory/decay", headers=headers(token)).json()
        assert state1["last_decay_date"], state1
        # 强制重跑成功后提示收敛、入口隐藏
        page.locator("#decay-force").click()
        expect(page.locator("#decay-detail")).to_contain_text("本次为强制重跑")
        expect(page.locator("#decay-detail")).to_contain_text(state1["last_decay_date"])
        expect(page.locator("#decay-force")).to_be_hidden()
        expect(page.locator("#decay-status")).not_to_contain_text("今天已执行过衰减")
    finally:
        context.close()
