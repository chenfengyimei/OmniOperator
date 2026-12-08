"""Authenticated V2 HTTP use cases use a fresh database and injected model."""

import uuid

from omni_test_support.v2.http import (
    LocalModel as LocalModel,
)
from omni_test_support.v2.http import (
    ModelReply as ModelReply,
)
from omni_test_support.v2.http import (
    ObjectService as ObjectService,
)
from omni_test_support.v2.http import (
    TestClient as TestClient,
)
from omni_test_support.v2.http import (
    build_index as build_index,
)
from omni_test_support.v2.http import (
    http_app as http_app,
)
from omni_test_support.v2.http import (
    json as json,
)
from omni_test_support.v2.http import (
    logging as logging,
)
from omni_test_support.v2.http import (
    time as time,
)


def test_auth_chat_and_revision_contract(tmp_path):
    with TestClient(http_app(tmp_path, model=LocalModel())) as client:
        declared = {
            (row["path"], row["method"])
            for row in build_index()["endpoints"]
            if row["scope"] == "v2" and row["path"].startswith("/api/v1/")
        }
        actual = {
            (path, method.upper())
            for path, methods in client.get("/openapi.json").json()["paths"].items()
            if path.startswith("/api/v1/")
            for method in methods
            if method.upper() in {"GET", "POST", "PUT", "DELETE"}
        }
        assert declared == actual
        assert client.get("/health/ready").status_code == 200
        assert client.get("/api/v1/agents").status_code == 401
        token = (tmp_path / "run/owner.token").read_text()
        client.headers["Authorization"] = "Bearer " + token
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        base = f"/api/v1/agents/{agent}"
        entry = client.get("/")
        assert entry.status_code == 200 and entry.url.path == "/workweb/"
        assert "data-workweb" in entry.text
        assert client.get("/workweb/feature-directory.json").json()["features"]
        assert client.get("/workweb/app.js").status_code == 200
        assert client.get("/workweb/missing.js").status_code == 404
        for path in ("/?page=skills", "/v1/", "/v2/?page=skills"):
            bookmark = client.get(path)
            assert bookmark.status_code == 200 and bookmark.url.path == "/workweb/"
            assert "data-workweb" in bookmark.text
            if "?page=" in path:
                assert bookmark.url.params["page"] == "skills"
        assert client.get("/workweb/panels/terminals.js").status_code == 200
        assert client.get("/assets/ui/tokens.css").status_code == 200
        for path in (
            "/assets/index.html",
            "/assets/ui/app/main.js",
            "/assets/ui/v2/main.js",
            "/assets/archive/index.html",
        ):
            assert client.get(path).status_code == 404
        cfg = client.get(base + "/settings").json()
        identity = cfg["value"]["model_profile_id"]
        profile = client.get(base + "/configurations/" + identity).json()
        assert (
            client.put(
                base + "/configurations/" + identity,
                json={
                    "name": profile["name"],
                    "enabled": True,
                    "revision": profile["revision"],
                    "value": {**profile["value"], "model": "fake"},
                },
            ).status_code
            == 200
        )
        payload = {"revision": cfg["revision"], "value": cfg["value"]}
        assert client.put(base + "/settings", json=payload).status_code == 200
        assert client.put(base + "/settings", json=payload).status_code == 409
        receipt = client.post(base + "/turns", json={"key": "test", "message": "hello"}).json()
        duplicate = client.post(base + "/turns", json={"key": "test", "message": "hello"}).json()
        assert duplicate["duplicate"] and receipt["run_id"] == duplicate["run_id"]
        for _ in range(100):
            run = client.get(base + "/runs/" + receipt["run_id"]).json()
            if run["state"] == "succeeded":
                break
            time.sleep(0.02)
        assert run["state"] == "succeeded", run
        messages = client.get(base + "/sessions/" + receipt["session_id"] + "/messages").json()["items"]
        assert [m["content"] for m in messages] == ["hello", "verified reply"]
        events = client.get(base + "/runs/" + receipt["run_id"] + "/events").json()
        assert events["next_cursor"] and events["stream"]["high_water"] > 0
        assert (
            client.get(
                base + "/runs/" + receipt["run_id"] + "/events", params={"cursor": events["next_cursor"]}
            ).json()["items"]
            == []
        )
        assert client.get("/api/chat").status_code == 404
        assert client.get("/api/v1/agents", headers={"Origin": "https://untrusted.example"}).status_code == 403
        assert "verified reply" not in client.get("/api/v1/system/logs").text
        logging.getLogger("omni.v2.http-test").error("diagnostic-query-marker")
        for _ in range(100):
            page = client.get("/api/v1/system/logs", params={"level": "ERROR", "component": "omni.v2.http-test"}).json()
            if page["items"]:
                break
            time.sleep(0.02)
        assert [row["message"] for row in page["items"]] == ["diagnostic-query-marker"]
        resumed = client.get("/api/v1/system/logs", params={"cursor": page["next_cursor"]})
        assert resumed.status_code == 200 and resumed.json()["items"] == []
        malformed = client.get("/api/v1/system/logs", params={"cursor": "broken"})
        assert malformed.status_code == 422 and malformed.json()["error"]["code"] == "invalid_log_cursor"
        assert client.get("/api/v1/system/logs", params={"limit": 501}).status_code == 422


def test_session_rename_updates_title_and_validates_input(tmp_path):
    with TestClient(http_app(tmp_path, model=LocalModel())) as client:
        client.headers["Authorization"] = "Bearer " + (tmp_path / "run/owner.token").read_text()
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        base = f"/api/v1/agents/{agent}"
        settings = client.get(base + "/settings").json()
        profile = client.get(base + "/configurations/" + settings["value"]["model_profile_id"]).json()
        assert (
            client.put(
                base + "/configurations/" + profile["id"],
                json={
                    "name": profile["name"],
                    "enabled": True,
                    "revision": profile["revision"],
                    "value": {**profile["value"], "model": "fake"},
                },
            ).status_code
            == 200
        )
        receipt = client.post(base + "/turns", json={"key": "rename", "message": "hello"}).json()
        session = receipt["session_id"]
        renamed = client.put(base + "/sessions/" + session, json={"title": "周末计划"})
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "周末计划"
        rows = client.get(base + "/sessions").json()["items"]
        assert next(row for row in rows if row["id"] == session)["title"] == "周末计划"
        assert client.put(base + "/sessions/" + session, json={"title": "  "}).status_code == 422
        assert client.put(base + "/sessions/" + session, json={"title": "x" * 81}).status_code == 422
        assert (
            client.put(base + "/sessions/00000000-0000-0000-0000-000000000000", json={"title": "缺失"}).status_code
            == 404
        )


def test_authenticated_objects_are_bounded_pinned_and_downloaded_as_attachments(tmp_path):
    with TestClient(http_app(tmp_path, model=LocalModel())) as client:
        assert (
            client.post("/api/v1/agents/00000000-0000-0000-0000-000000000000/objects", content=b"private").status_code
            == 401
        )
        client.headers["Authorization"] = "Bearer " + (tmp_path / "run/owner.token").read_text(encoding="utf-8")
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        base = f"/api/v1/agents/{agent}/objects"
        published = client.post(base, content=b"<private document>", headers={"Content-Type": "text/html"})
        assert published.status_code == 201
        row = published.json()
        assert row["pinned"] and row["revision"] == 1
        assert client.post(base, content=b"<private document>").json()["id"] == row["id"]
        content = client.get(base + "/" + row["id"] + "/content")
        assert content.content == b"<private document>"
        assert content.headers["content-type"] == "application/octet-stream"
        assert content.headers["content-disposition"].startswith("attachment;")
        assert content.headers["x-content-type-options"] == "nosniff"
        update = {"pinned": False, "revision": 1}
        assert client.put(base + "/" + row["id"] + "/pin", json=update).status_code == 200
        assert client.put(base + "/" + row["id"] + "/pin", json=update).status_code == 409
        assert client.post(base, content=b"x" * (16 * 1024 * 1024 + 1)).status_code == 413
        assert len(client.get(base).json()["items"]) == 1
        assert "<private document>" not in client.get("/api/v1/system/logs").text


def test_unhandled_http_error_keeps_request_identity_without_exception_payload(tmp_path, monkeypatch):
    async def failed(*args, **kwargs):
        raise RuntimeError("private-http-exception-canary")

    monkeypatch.setattr(ObjectService, "page", failed)
    with TestClient(http_app(tmp_path, model=LocalModel()), raise_server_exceptions=False) as client:
        client.headers["Authorization"] = "Bearer " + (tmp_path / "run/owner.token").read_text(encoding="utf-8")
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        response = client.get(f"/api/v1/agents/{agent}/objects")
        assert response.status_code == 500
        identity = response.json()["error"]["request_id"]
        assert identity and response.headers["x-request-id"] == identity
    content = (tmp_path / "logs/runtime.jsonl").read_text(encoding="utf-8")
    rows = [json.loads(line) for line in content.splitlines()]
    matched = [row for row in rows if row["event"] == "http.failed"]
    assert len(matched) == 1 and matched[0]["request_id"] == identity
    assert "RuntimeError" in matched[0]["exception"] and "private-http-exception-canary" not in content


def test_people_documents_accounts_and_erasure_use_new_contracts(tmp_path):
    with TestClient(http_app(tmp_path, model=LocalModel())) as client:
        client.headers["Authorization"] = "Bearer " + (tmp_path / "run/owner.token").read_text(encoding="utf-8")
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        base = f"/api/v1/agents/{agent}"
        owner = client.get(base + "/people/owner").json()
        assert (
            client.post(base + "/people", json={"name": "fake owner", "owner_id": owner["owner_id"]}).status_code == 422
        )
        person = client.post(base + "/people", json={"name": "A person"}).json()
        target = base + "/people/" + person["id"]
        assert (
            client.post(
                target + "/accounts", json={"channel": "qq", "external_id": "123", "verification": "verified"}
            ).status_code
            == 422
        )
        binding = client.post(target + "/accounts", json={"channel": "qq", "external_id": "123"})
        assert binding.status_code == 201 and binding.json()["verification"] == "manual"
        document = client.put(
            target + "/documents/profile", json={"entry_id": None, "revision": 0, "content": "a private profile"}
        )
        assert document.status_code == 200
        entry = document.json()
        assert client.get(base + "/memory").json()["items"] == []
        assert client.get(base + "/memory/" + entry["entry_id"] + "/revisions").json()["items"][0]["sources"][0][
            "manual_audit_id"
        ]
        assert (
            client.put(
                target + "/documents/profile", json={"entry_id": None, "revision": 0, "content": "stale"}
            ).status_code
            == 409
        )
        assert client.delete(target, params={"revision": 1}).status_code == 409
        fresh = client.get(target).json()
        assert client.delete(target, params={"revision": fresh["revision"]}).status_code == 200
        assert client.get(target).status_code == 410
        erased = client.get(base + "/memory/" + entry["entry_id"] + "/revisions").json()["items"]
        assert erased[0]["erased"] and erased[0]["content"] == "" and erased[0]["sources"] == []
        assert client.delete(base + "/people/" + owner["id"], params={"revision": owner["revision"]}).status_code == 409


def test_schedule_api_validation_scope_pagination_and_soft_archive(tmp_path):
    with TestClient(http_app(tmp_path, model=LocalModel())) as client:
        token = (tmp_path / "run/owner.token").read_text()
        client.headers["Authorization"] = "Bearer " + token
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        base = f"/api/v1/agents/{agent}/schedules"
        payload = {"name": "calendar", "value": {"prompt": "private-schedule-canary"}}
        response = client.post(base, json=payload)
        assert response.status_code == 201, response.text
        row = response.json()
        assert not row["enabled"] and row["progress"]["next_at"] is None
        assert client.get(base, params={"limit": 201}).status_code == 422
        assert client.get(base, params={"limit": 1}).json()["next_after"] == row["id"]
        assert client.get(base, params={"after": row["id"]}).json()["items"] == []
        assert client.put(base + "/" + row["id"], json={**payload, "revision": 0}).status_code == 409
        assert client.post(base, json={**payload, "enabled": "yes"}).status_code == 422
        assert client.post(base, json={**payload, "value": {"prompt": "x", "timezone": "../UTC"}}).status_code == 422
        assert (
            client.post(
                base,
                json={
                    **payload,
                    "value": {"prompt": "x", "kind": "once", "expression": "", "start_at": "2020-01-01T00:00:00"},
                },
            ).status_code
            == 422
        )
        assert client.post(base, content=b"x" * 100001).status_code == 413
        assert client.get(base + "/" + row["id"] + "/history").json()["items"][0]["prompt"] == "private-schedule-canary"
        assert client.delete(base + "/" + row["id"], params={"revision": 1}).status_code == 200
        assert client.get(base).json()["items"] == []
        archived = client.get(base, params={"include_archived": True}).json()["items"]
        assert archived[0]["id"] == row["id"] and archived[0]["deleted_at"]
        assert client.get(base + "/" + row["id"]).json()["deleted_at"]
        assert "private-schedule-canary" not in client.get("/api/v1/system/logs").text


def test_runtime_tools_preview_is_scoped_readonly_and_creates_no_run(tmp_path):
    """W22：发送前查询只用当前作用域和有效授权，不创建会话／Run，撤权与跨 Agent 不泄漏。"""
    with TestClient(http_app(tmp_path, model=LocalModel())) as client:
        client.headers["Authorization"] = "Bearer " + (tmp_path / "run/owner.token").read_text()
        agent = client.get("/api/v1/agents").json()["items"][0]["id"]
        base = f"/api/v1/agents/{agent}"
        assert client.get(base + "/runtime-tools").status_code == 200
        preview = client.get(base + "/runtime-tools").json()
        assert preview["scope"]["agent_id"] == agent
        assert preview["scope"]["session_kind"] == "new"
        assert preview["scope"]["available"] is True
        names = {item["name"] for item in preview["items"]}
        assert {"files_read", "files_write", "files_search"} <= names
        read = next(item for item in preview["items"] if item["name"] == "files_read")
        assert read["prefill"] is True and read["source"] == "builtin"
        assert any(parameter["name"] for parameter in read["parameters"])
        assert client.get(base + "/runtime-tools?mode=unknown").status_code == 422
        assert client.get(base + "/runtime-tools?limit=0").status_code == 422
        assert client.get(base + "/runs").json()["items"] == []

        settings = client.get(base + "/settings").json()
        disabled = {**settings["value"], "disabled_tools": ["files_read"]}
        assert (
            client.put(base + "/settings", json={"revision": settings["revision"], "value": disabled}).status_code
            == 200
        )
        revoked = client.get(base + "/runtime-tools").json()
        assert "files_read" not in {item["name"] for item in revoked["items"]}
        assert "files_write" in {item["name"] for item in revoked["items"]}
        assert client.get(base + "/runs").json()["items"] == []

        other = client.post("/api/v1/agents", json={"name": "另一个空间"}).json()
        other_base = f"/api/v1/agents/{other['id']}"
        receipt = client.post(other_base + "/turns", json={"key": "w22-other", "message": "你好"})
        assert receipt.status_code == 202, receipt.text
        session = receipt.json()["session_id"]
        deadline = time.monotonic() + 10
        while client.get(other_base + f"/runs/{receipt.json()['run_id']}").json()["state"] not in {
            "succeeded",
            "failed",
        }:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        hidden = client.get(base + "/runtime-tools", params={"session_id": session})
        assert hidden.status_code == 404, hidden.text
        assert client.get(base + "/runtime-tools", params={"session_id": str(uuid.uuid4())}).status_code == 404
        assert client.get(base + "/runs").json()["items"] == []


def test_runtime_tools_plugin_mcp_drafts_snapshot_and_list_version(tmp_path):
    """W23–W25：插件/MCP 公开参数草稿、快照只读核对、列表版本与分页一致性。"""
    from omni_test_support.v2.mcp_flow import authorize_search, configure, connect, owner_client
    from omni_test_support.v2.v2_extension_helpers import authorization, installation, plugin_source
    from omni_test_support.v2.v2_mcp_helpers import stdio_server

    client, agent, base = owner_client(tmp_path, LocalModel())
    try:
        source = plugin_source(tmp_path / "plugin")
        installed = client.post(base + "/extensions", json=installation(source))
        assert installed.status_code == 201, installed.text
        extension = installed.json()
        enabled = client.put(base + f"/extensions/{extension['id']}/authorization", json=authorization(extension))
        assert enabled.status_code == 200, enabled.text

        first = client.get(base + "/runtime-tools").json()
        assert isinstance(first["list_version"], str) and len(first["list_version"]) == 64
        plugin = client.get(base + "/runtime-tools", params={"lookup": "ext__fixture__echo"}).json()["items"][0]
        assert plugin["source"] == "extension"
        assert plugin["draft"]["available"] is True, plugin
        assert plugin["draft"]["fields"] == [
            {
                "name": "value",
                "type": "string",
                "required": True,
                "control": "text",
                "minLength": 0,
                "maxLength": 1024,
            }
        ], plugin["draft"]
        assert len(plugin["definition"]) == 64 and plugin["prefill"] is False

        page = client.get(base + "/runtime-tools", params={"limit": 1}).json()
        second = client.get(base + "/runtime-tools", params={"limit": 1, "cursor": page["next_cursor"]}).json()
        assert page["list_version"] == second["list_version"] == first["list_version"]

        looked = client.get(base + "/runtime-tools", params={"lookup": plugin["name"], "snapshot": "true"}).json()
        assert len(looked["items"]) == 1, looked
        assert looked["items"][0]["snapshot"]["state"] == "verified", looked["items"][0]
        assert client.get(base + "/runtime-tools", params={"snapshot": "true"}).status_code == 422

        cache = tmp_path / "cache/extensions" / agent / str(extension["package_sha256"])
        entry = cache / "plugin.py"
        entry.write_bytes(entry.read_bytes() + b"\n# owner-visible drift fixture\n")
        drifted = client.get(base + "/runtime-tools", params={"lookup": plugin["name"], "snapshot": "true"}).json()
        assert drifted["items"][0]["snapshot"]["state"] == "drift_confirmed", drifted["items"][0]

        moved = cache.with_name(cache.name + "-away")
        cache.rename(moved)
        try:
            missing = client.get(base + "/runtime-tools", params={"lookup": plugin["name"], "snapshot": "true"}).json()
        finally:
            moved.rename(cache)
        assert missing["items"][0]["snapshot"]["state"] == "cache_missing", missing["items"][0]

        value, _ = stdio_server(tmp_path / "mcp")
        config = configure(client, base, "mcp-alpha", value)
        connection = connect(client, base, config)
        assert connection["connected"] is True, connection
        catalog = client.get(base + f"/mcp/servers/{config['id']}/catalog").json()
        authorize_search(client, base, config, catalog["items"][0])
        mcp_name = catalog["items"][0].get("exposed_name") or ("mcp__mcp-alpha__" + str(catalog["items"][0]["name"]))
        mcp_tool = client.get(base + "/runtime-tools", params={"lookup": mcp_name}).json()["items"][0]
        assert mcp_tool["source"] == "mcp", mcp_tool
        assert mcp_tool["draft"]["available"] is True, mcp_tool["draft"]
        assert [field["name"] for field in mcp_tool["draft"]["fields"]] == ["q"]
        mcp_snapshot = client.get(
            base + "/runtime-tools", params={"lookup": mcp_tool["name"], "snapshot": "true"}
        ).json()
        assert mcp_snapshot["items"][0]["snapshot"]["state"] == "not_applicable"

        current_revision = client.get(base + f"/extensions/{extension['id']}").json()["revision"]
        disabled = client.post(base + f"/extensions/{extension['id']}/disable", json={"revision": current_revision})
        assert disabled.status_code == 200, disabled.text
        revoked = client.get(base + "/runtime-tools").json()
        assert plugin["name"] not in {
            item["name"]
            for item in client.get(base + "/runtime-tools", params={"lookup": plugin["name"]}).json()["items"]
        }
        assert revoked["list_version"] != first["list_version"]
        gone = client.get(base + "/runtime-tools", params={"lookup": plugin["name"], "snapshot": "true"}).json()
        assert gone["items"] == [] and gone["snapshot"]["state"] == "not_authorized", gone
        assert client.get(base + "/runs").json()["items"] == []
    finally:
        client.close()
