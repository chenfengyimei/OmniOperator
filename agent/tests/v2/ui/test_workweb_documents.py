"""资料列表/修订历史游标分页与索引状态如实呈现（WorkWeb 工具与文件页）。"""

from __future__ import annotations

import uuid

import pytest
from omni_test_support.v2.http import LocalModel
from playwright.sync_api import expect
from test_workweb_ui import _serve_workweb, configure_fixture_model

from omni.adapters.persistence.sqlalchemy_access import database_engine


@pytest.fixture
def documents_server(tmp_path):
    with _serve_workweb(tmp_path, LocalModel()) as value:
        yield (*value, tmp_path)


def headers(token):
    return {"Authorization": "Bearer " + token}


def connect(page, origin):
    page.goto(origin + "/workweb/")
    expect(page.locator("#connection-status")).to_have_text("已连接实例")


def open_files(page):
    page.get_by_role("button", name="工具与文件", exact=True).click()
    expect(page.locator("#work-title")).to_have_text("工具与文件")
    expect(page.locator("#document-section")).to_be_visible()


def bridge_engine(home):
    return database_engine(home / "data/omni.db")


def test_document_list_paginates_with_server_cursor(documents_server, ui_browser):
    """列表超过单页上限时按服务端游标续载，载入完成后如实显示总数。"""
    origin, token, home = documents_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        real_ids = ("00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000a2")
        for index, document_id in enumerate(real_ids):
            created = page.request.post(
                base + "/documents",
                headers=headers(token),
                data={
                    "document_id": document_id,
                    "title": f"散步手记 {index + 1}",
                    "content": f"傍晚沿河走一圈，第 {index + 1} 次记录。",
                    "revision": 0,
                },
            )
            assert created.status == 201, created.text()
        # 桥接种子：单事务插入 100 份靠后的合成资料；修订行 redacted、无对象，满足延迟外键与 bounds。
        engine = bridge_engine(home)
        try:
            with engine.connect() as connection:
                connection.info["omni_write"] = True
                with connection.begin():
                    sample = (
                        connection.exec_driver_sql(
                            "SELECT agent_id, created_at, authored_audit_id FROM document_revisions WHERE document_id=?",
                            (real_ids[0],),
                        )
                        .mappings()
                        .one()
                    )
                    for i in range(100):
                        document_id = f"fffffe00-{i:04x}-4abc-8abc-{i:04x}00000000"
                        assert len(document_id) == 36
                        connection.exec_driver_sql(
                            "INSERT INTO source_documents (id, agent_id, created_at, title, revision, deleted_at)"
                            " VALUES (?,?,?,?,1,NULL)",
                            (document_id, sample["agent_id"], sample["created_at"], f"合成分页资料 {i:03d}"),
                        )
                        connection.exec_driver_sql(
                            "INSERT INTO document_revisions (id, agent_id, created_at, document_id, revision, title,"
                            " object_id, sha256, bytes, chars, authored_audit_id, redacted_at, text_index_version,"
                            " active_vector_build_id) VALUES (?,?,?,?,1,?,NULL,?,?,?,?,?,?,NULL)",
                            (
                                str(uuid.uuid4()),
                                sample["agent_id"],
                                sample["created_at"],
                                document_id,
                                f"合成分页资料 {i:03d}",
                                "a" * 64,
                                1,
                                1,
                                sample["authored_audit_id"],
                                sample["created_at"],
                                "text-v1",
                            ),
                        )
        finally:
            engine.dispose()
        connect(page, origin)
        open_files(page)
        expect(page.locator("#document-more")).to_be_visible()
        assert page.locator("#document-list > li").count() == 100
        expect(page.locator("#documents-status")).to_contain_text("已载入 100 份资料")
        expect(page.locator("#documents-status")).to_contain_text("还有更多")
        # 真实资料在第一页且恰好出现一次。
        expect(page.locator("#document-list").get_by_text("散步手记 1")).to_have_count(1)
        page.locator("#document-more").click()
        expect(page.locator("#document-more")).to_be_hidden()
        assert page.locator("#document-list > li").count() == 102
        expect(page.locator("#documents-status")).to_have_text("已载入全部 102 份资料。")
        expect(page.locator("#document-list").get_by_text("合成分页资料 099")).to_have_count(1)
    finally:
        context.close()


def test_document_history_loads_older_revisions_with_cursor(documents_server, ui_browser):
    """修订历史超过单页时按游标续载更早修订，旧版只读可回看。"""
    origin, token, home = documents_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        document_id = "00000000-0000-4000-8000-0000000000b1"
        created = page.request.post(
            base + "/documents",
            headers=headers(token),
            data={
                "document_id": document_id,
                "title": "迭代手记",
                "content": "初版正文。",
                "revision": 0,
            },
        )
        assert created.status == 201, created.text()
        for revision in (1, 2):
            saved = page.request.put(
                base + "/documents/" + document_id,
                headers=headers(token),
                data={
                    "title": "迭代手记",
                    "content": f"第 {revision + 1} 版正文。",
                    "revision": revision,
                },
            )
            assert saved.status == 200, saved.text()
        # 桥接种子：单事务补充修订 4..53，整行复制第 1 修订（真实对象与审计引用）。
        engine = bridge_engine(home)
        try:
            with engine.connect() as connection:
                connection.info["omni_write"] = True
                with connection.begin():
                    for revision in range(4, 54):
                        connection.exec_driver_sql(
                            "INSERT INTO document_revisions (id, agent_id, created_at, document_id, revision, title,"
                            " object_id, sha256, bytes, chars, authored_audit_id, redacted_at, text_index_version,"
                            " active_vector_build_id) SELECT ?, agent_id, created_at, document_id, ?, title, object_id,"
                            " sha256, bytes, chars, authored_audit_id, redacted_at, text_index_version,"
                            " active_vector_build_id FROM document_revisions WHERE document_id=? AND revision=1",
                            (str(uuid.uuid4()), revision, document_id),
                        )
        finally:
            engine.dispose()
        connect(page, origin)
        open_files(page)
        row = page.locator("#document-list > li").filter(has_text="迭代手记")
        row.locator("button", has_text="打开").click()
        expect(page.locator("#document-read-dialog")).to_be_visible()
        expect(page.locator("#document-history-wrap")).to_be_visible()
        assert page.locator("#document-history > li").count() == 50
        expect(page.locator("#document-history-more")).to_be_visible()
        page.locator("#document-history-more").click()
        expect(page.locator("#document-history-more")).to_be_hidden()
        assert page.locator("#document-history > li").count() == 53
        expect(page.locator("#document-read-status")).to_contain_text("已载入 53 条修订记录")
        page.locator("#document-history > li").filter(has_text="第 1 版").locator(
            "button", has_text="查看第 1 版"
        ).click()
        expect(page.locator("#document-read-note")).to_contain_text("正在查看第 1 版")
        expect(page.locator("#document-read-note")).to_contain_text("只读")
    finally:
        context.close()


def test_document_index_status_reports_vector_fallback_truthfully(documents_server, ui_browser):
    """索引状态如实显示全文可用与语义降级原因；搜索走真实全文检索。"""
    origin, token, _home = documents_server
    context = ui_browser.new_context(viewport={"width": 1440, "height": 900})
    try:
        page = context.new_page()
        agents = configure_fixture_model(page, origin, token)
        agent = agents[0]["id"]
        base = origin + "/api/v1/agents/" + agent
        created = page.request.post(
            base + "/documents",
            headers=headers(token),
            data={
                "title": "河边手记",
                "content": "傍晚沿河走一圈，旧书店还亮着灯。",
                "revision": 0,
            },
        )
        assert created.status == 201, created.text()
        connect(page, origin)
        open_files(page)
        row = page.locator("#document-list > li").filter(has_text="河边手记")
        row.locator("button", has_text="打开").click()
        expect(page.locator("#document-read-dialog")).to_be_visible()
        expect(page.locator("#document-index-status")).to_contain_text("全文索引已就绪")
        vector_line = page.locator("#document-index-vector")
        expect(vector_line).to_contain_text("语义索引暂不可用")
        expect(vector_line).to_contain_text("搜索使用全文检索")
        expect(page.locator("#document-rebuild-index")).to_be_visible()
        page.locator("#document-rebuild-index").click()
        expect(page.locator("#document-index-status")).to_contain_text("全文索引已重建")
        expect(page.locator("#document-index-vector")).to_contain_text("搜索使用全文检索")
        page.locator("#document-read-close").click()
        expect(page.locator("#document-read-dialog")).to_be_hidden()
        page.locator("#document-search").fill("旧书店")
        page.locator("#document-search-submit").click()
        expect(page.locator("#document-search-status")).to_contain_text("找到 1 条")
        expect(page.locator("#document-results")).to_contain_text("河边手记")
    finally:
        context.close()
