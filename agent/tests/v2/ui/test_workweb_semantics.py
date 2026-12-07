"""语义索引/降级/维护（WorkWeb 工具与文件页长期记忆区块）。

三项覆盖：
1. 真实本地向量注入下的混合召回与语义候选决定闭环（建立索引 → 搜索 → 生成候选 → 标记 → 撤销）。
2. 无向量组件时状态、检索与维护入口的降级如实呈现。
3. 选择守卫（2–32 条）与决定 409 后的如实提示。
"""

from __future__ import annotations

import pytest
from omni_test_support.v2.http import LocalModel
from omni_test_support.v2.memory_semantics import Vectors
from playwright.sync_api import expect
from test_workweb_ui import _serve_workweb, configure_fixture_model


@pytest.fixture
def semantic_server(tmp_path, monkeypatch):
    """与 workweb_server 相同的隔离实例，额外注入可用的本地向量 fixture。"""
    import test_workweb_ui as harness

    original = harness.http_app
    monkeypatch.setattr(harness, "http_app", lambda *a, **k: original(*a, vectorizer=Vectors(), **k))
    with _serve_workweb(tmp_path, LocalModel()) as value:
        yield value


@pytest.fixture
def degraded_server(tmp_path):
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


def test_hybrid_recall_and_semantic_decisions(semantic_server, ui_browser):
    """本地向量可用：建立索引、混合召回、生成候选并完成标记/撤销闭环。"""
    origin, token = semantic_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        facts = seed_facts(page, base, token, ["我喜欢喝茶", "每天都喝茶"])
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_files(page)
        expect(page.locator("#semantic-status")).to_contain_text("本地向量可用")
        # 勾选两条事实
        for fact in facts:
            page.get_by_role("checkbox", name=f"选择事实 {fact['id']}", exact=True).check()
        expect(page.locator("#semantic-propose")).to_contain_text("已选 2 条")
        # 建立索引
        page.locator("#semantic-index").click()
        expect(page.locator("#semantic-index-status")).to_contain_text("本页 2 条，已就绪 2 条")
        expect(page.locator("#semantic-index-status")).to_contain_text("已到末尾")
        # 生成候选
        page.locator("#semantic-propose").click()
        expect(page.locator("#semantic-detail")).to_contain_text("1 项相关候选")
        expect(page.locator("#semantic-detail")).to_contain_text("仅标记相关，不合并、删除或抑制召回")
        # 确认框默认取消，Esc/取消后可重新决定
        page.locator("#semantic-detail").get_by_role("button", name="标记为相关", exact=True).click()
        expect(page.locator("#semantic-decide-dialog")).to_be_visible()
        page.locator("#semantic-decide-cancel").click()
        expect(page.locator("#semantic-decide-dialog")).not_to_be_visible()
        page.locator("#semantic-detail").get_by_role("button", name="标记为相关", exact=True).click()
        page.locator("#semantic-decide-confirm").click()
        expect(page.locator("#semantic-detail")).to_contain_text("accepted")
        # 撤销
        page.locator("#semantic-detail").get_by_role("button", name="撤销关联", exact=True).click()
        page.locator("#semantic-decide-confirm").click()
        expect(page.locator("#semantic-detail")).to_contain_text("revoked")
        # 混合召回：搜索后列表如实显示模式（此时不再有勾选）
        page.locator("#memory-search").fill("茗")
        page.locator("#memory-search-submit").click()
        expect(page.locator("#memory-list").get_by_text("我喜欢喝茶")).to_have_count(1)
        expect(page.locator("#memory-search-status")).to_contain_text("混合召回")
        # 服务端回读一致
        report = page.request.get(
            origin + "/api/v1/agents/" + agent + "/memory/semantics", headers=headers(token)
        ).json()
        assert report["items"], report
        batch_id = report["items"][0]["id"]
        detail = page.request.get(
            origin + "/api/v1/agents/" + agent + "/memory/semantics/" + batch_id, headers=headers(token)
        ).json()
        assert detail["candidate_count"] == 1 and detail["links"][0]["state"] == "revoked", detail
    finally:
        context.close()


def test_semantic_degradation_reports_reason_truthfully(degraded_server, ui_browser):
    """无向量组件：状态行给出原因，检索如实标全文，维护与候选入口分别提示。"""
    origin, token = degraded_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        seed_facts(page, base, token, ["我喜欢骑车"])
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_files(page)
        expect(page.locator("#semantic-status")).to_contain_text("当前使用全文检索")
        # 全文检索仍可用，且状态行不虚报混合召回
        page.locator("#memory-search").fill("骑车")
        page.locator("#memory-search-submit").click()
        expect(page.locator("#memory-list").get_by_text("我喜欢骑车")).to_have_count(1)
        expect(page.locator("#memory-search-status")).to_contain_text("找到 1 条")
        expect(page.locator("#memory-search-status")).not_to_contain_text("混合召回")
        # 维护入口如实报告不可用
        page.locator("#semantic-index").click()
        expect(page.locator("#semantic-index-status")).to_contain_text("暂时无法建立索引")
        # 候选入口选择不足的守卫先于请求
        page.locator("#semantic-propose").click()
        expect(page.locator("#semantic-status")).to_contain_text("选择 2–32 条")
    finally:
        context.close()


def test_conflict_after_change_reports_refresh_needed(semantic_server, ui_browser):
    """候选被外部改变后决定返回冲突：确认框内提示刷新核查，不直接重试。"""
    origin, token = semantic_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        seed_facts(page, base, token, ["我喜欢喝茶", "每天都喝茶"])
        page.goto(origin + "/workweb/")
        expect(page.locator("#connection-status")).to_have_text("已连接实例")
        open_files(page)
        # 直接走 API 建立索引并生成候选（选择组合需要可复现的请求键）
        indexed = page.request.post(base + "/memory/index?limit=32", headers=headers(token))
        assert indexed.status == 200, indexed.text()
        memories = page.request.get(base + "/memory", headers=headers(token)).json()["items"]
        sources = [{"memory_id": row["id"], "revision": row["revision"]} for row in memories]
        proposed = page.request.post(
            base + "/memory/semantics",
            headers=headers(token),
            data={
                "key": "00000000-0000-4000-8000-00000000c0de",
                "sources": sources,
            },
        )
        assert proposed.status == 201, proposed.text()
        batch = proposed.json()
        # 页面选择该批次并加载详情快照（此时仍是 pending / revision 1）
        page.locator("#semantic-refresh").click()
        select = page.locator("#semantic-batches")
        select.select_option(batch["id"])
        expect(page.locator("#semantic-detail")).to_contain_text("pending")
        # 外部用正确快照先完成标记（行 revision 1→2, state accepted）
        applied = page.request.post(
            base + "/memory/semantic-links/" + batch["links"][0]["id"] + "/decision",
            headers=headers(token),
            data={
                "revision": batch["links"][0]["revision"],
                "fingerprint": batch["links"][0]["fingerprint"],
                "epoch": batch["history_epoch"],
                "decision": "apply",
            },
        )
        assert applied.status in (200, 201), applied.text()
        # 页面旧快照决定 → 服务端 409 → 确认框内提示，不自动重试
        page.locator("#semantic-detail").get_by_role("button", name="标记为相关", exact=True).click()
        page.locator("#semantic-decide-confirm").click()
        expect(page.locator("#semantic-decide-status")).to_contain_text("候选或来源已变化")
        expect(page.locator("#semantic-decide-dialog")).to_be_visible()
    finally:
        context.close()
