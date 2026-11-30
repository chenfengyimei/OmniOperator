"""W01.4 的对齐守卫：实例接口、逐接口对照表与功能目录三者不许漂移。

守卫把三个来源互相咬合，任何一个单独动过都会立刻被点名：

- 孤立入口：当前实例 OpenAPI 里的每个方法-路径组合，必须落在逐接口对照表
  或目录动作合同里；两边都没有时打印方法与路径；
- 过期登记：对照表里的每一行必须仍是当前实例真的提供的端点，避免文档登记
  已删除或已改形的路由；
- 字段对齐：目录动作声明的输入字段必须落在该端点的路径占位符、查询参数或
  请求体 schema 里；请求体里必填的字段必须被动作声明——后端新增必填字段
  而目录没跟上时，反向检查会点名。

手动读取正文的端点（``bounded_configuration`` 系）在 OpenAPI 里没有请求体
schema，字段以处理函数源码为准（对照表已逐行列出），这类动作豁免 schema
检查，豁免数量在守卫输出里显式报告，不静默跳过。GET/DELETE 上的查询参数
同理：``request.query_params`` 手动解析的参数名不进 OpenAPI，出现在下面的
``MANUALLY_PARSED_QUERY_FIELDS`` 里才豁免；新查询字段出现而未登记时守卫
点名，登记处是这份清单与对照表的说明列。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from omni_test_support.paths import REPOSITORY_ROOT as REPOSITORY_ROOT

from omni.composition.http import http_app

ROOT = REPOSITORY_ROOT
DIRECTORY = ROOT / "WorkWeb/ui/feature-directory.json"
API_MAP = ROOT / "docs/v/WORKWEB_API_MAP.md"

BODY_METHODS = {"POST", "PUT", "PATCH"}

# 实例在处理函数里手动 request.query_params 解析的查询参数名。OpenAPI 的
# parameters 里看不到它们，目录声明这些字段时以处理函数源码为准。
# 新增手动查询参数时必须登记到这里，否则字段守卫会把它当作编造的字段。
MANUALLY_PARSED_QUERY_FIELDS = {
    "challenge",
    "content",
    "cursor",
    "end",
    "object_id",
    "query",
    "revision",
    "shell",
    "type",
}


@pytest.fixture(scope="module")
def openapi() -> dict:
    """The OpenAPI document the current instance really serves."""
    with TemporaryDirectory() as tmp:
        document = http_app(Path(tmp)).openapi()
    return document


def api_map_operations() -> set[tuple[str, str]]:
    """Every method-path row of the per-endpoint map, called or not."""
    rows = set()
    for line in API_MAP.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\| `([A-Z]+) (/[^`]+)` \|", line)
        if match:
            rows.add((match.group(1), match.group(2)))
    return rows


def directory_features() -> list[dict]:
    return json.loads(DIRECTORY.read_text(encoding="utf-8"))["features"]


def directory_contracts(features: list[dict]) -> set[tuple[str, str]]:
    """Method-path pairs the catalog promises, in actions and readbacks."""
    pairs = set()
    for feature in features:
        for action in feature["actions"]:
            contract = action["contract"]
            if contract["type"] == "http":
                pairs.add((contract["method"].upper(), contract["path"]))
            readback = action.get("readback", {})
            if readback.get("method"):
                pairs.add((readback["method"].upper(), readback["path"]))
    return pairs


def orphaned_operations(
    served: set[tuple[str, str]], documented: set[tuple[str, str]], promised: set[tuple[str, str]]
) -> list[tuple[str, str]]:
    """Operations that neither the map nor the catalog accounts for."""
    return sorted(served - documented - promised)


def stale_documented_rows(
    documented: set[tuple[str, str]], served: set[tuple[str, str]]
) -> list[tuple[str, str]]:
    """Rows the map still documents but the instance no longer serves."""
    return sorted(documented - served)


def resolved_body(schema_ref: dict, components: dict) -> dict | None:
    """The request-body schema of one operation, following $ref."""
    reference = schema_ref.get("$ref", "")
    if reference:
        name = reference.rsplit("/", 1)[-1]
        return components.get("schemas", {}).get(name)
    return schema_ref or None


def field_problems(
    features: list[dict], document: dict
) -> tuple[list[tuple[str, str, str, str, str]], list[tuple[str, str, str, str, str]], int]:
    """Field mismatches as (feature, action, field, method, path).

    The first list holds fields the action declares that the operation does
    not accept; the second holds required body fields the action forgot.
    The number is how many actions were exempt because the route parses its
    body by hand and the OpenAPI document has no schema for it.
    """
    components = document.get("components", {})
    forward: list[tuple[str, str, str, str, str]] = []
    backward: list[tuple[str, str, str, str, str]] = []
    exempt = 0
    for feature in features:
        for action in feature["actions"]:
            contract = action["contract"]
            if contract["type"] != "http":
                continue
            method, path = contract["method"].upper(), contract["path"]
            operation = document["paths"].get(path, {}).get(method.lower())
            if operation is None:
                continue
            body = operation.get("requestBody")
            if method in BODY_METHODS and not body:
                exempt += 1
                continue
            path_parameters = set(re.findall(r"\{([^}]+)\}", path))
            parameters = {item["name"] for item in operation.get("parameters", [])}
            allowed = path_parameters | parameters
            declared = set(action.get("fields", []))
            if body:
                schema = resolved_body(
                    body.get("content", {}).get("application/json", {}).get("schema", {}), components
                )
                if schema:
                    allowed |= set(schema.get("properties", {}))
                    for missing in sorted(set(schema.get("required", [])) - declared):
                        backward.append((feature["id"], action["name"], missing, method, path))
            unknown = declared - allowed
            manual = {
                field
                for field in unknown
                if method not in BODY_METHODS and field in MANUALLY_PARSED_QUERY_FIELDS
            }
            exempt += len(manual)
            for bad in sorted(unknown - manual):
                forward.append((feature["id"], action["name"], bad, method, path))
    return forward, backward, exempt


# ------------------------------------------------------------------ 守卫用例


def test_every_openapi_operation_lands_in_the_map_or_the_catalog(openapi):
    served = {(method.upper(), path) for path, spec in openapi["paths"].items() for method in spec}
    features = directory_features()
    orphaned = orphaned_operations(served, api_map_operations(), directory_contracts(features))
    if orphaned:
        for method, path in orphaned:
            print(f"孤立入口 {method} {path} —— 对照表与功能目录都没有登记")
    assert not orphaned, "instance serves endpoints that neither the map nor the catalog accounts for"


def test_every_api_map_row_is_still_a_live_operation(openapi):
    served = {(method.upper(), path) for path, spec in openapi["paths"].items() for method in spec}
    stale = stale_documented_rows(api_map_operations(), served)
    if stale:
        for method, path in stale:
            print(f"过期登记 {method} {path} —— 当前实例已不再提供")
    assert not stale, "the map documents operations the instance no longer serves"


def test_directory_action_fields_exist_in_the_operation_contract(openapi):
    features = directory_features()
    forward, _backward, exempt = field_problems(features, openapi)
    if forward:
        for feature_id, action, field, method, path in forward:
            print(f"未知字段 {method} {path} · {field} —— {feature_id} / {action}")
    print(f"手动解析正文的动作 {exempt} 条，字段以处理函数源码与对照表为准。")
    assert not forward, "the catalog declares input fields the operation does not accept"


def test_required_request_fields_are_declared_by_the_action(openapi):
    features = directory_features()
    _forward, backward, _exempt = field_problems(features, openapi)
    if backward:
        for feature_id, action, field, method, path in backward:
            print(f"漏登必填 {method} {path} · {field} —— {feature_id} / {action}")
    assert not backward, "the operation requires fields the catalog action does not declare"


# ------------------------------------------------------------------ 反例


def test_the_guard_names_an_orphan_endpoint_when_a_map_row_is_removed(openapi):
    served = {(method.upper(), path) for path, spec in openapi["paths"].items() for method in spec}
    rows = api_map_operations()
    captures = "GET", "/api/v1/agents/{agent_id}/sessions/{session_id}/captures"
    fewer = rows - {captures}
    # 纯函数反例：登记少一行、目录也不承诺时，守卫必须点名失去登记的操作。
    assert captures in orphaned_operations(served, fewer, set())
    assert orphaned_operations(served, rows, directory_contracts(directory_features())) == []


def test_the_guard_names_the_field_when_an_action_declares_an_unknown_one(openapi):
    features = directory_features()
    broken = []
    for feature in features:
        copy = json.loads(json.dumps(feature))
        if copy["id"] == "objects.pin":
            copy["actions"][0]["fields"] = ["object_id", "pinned", "revision", "colour"]
        broken.append(copy)
    forward, _backward, _exempt = field_problems(broken, openapi)
    assert forward == [
        ("objects.pin", "固定或取消固定", "colour", "PUT", "/api/v1/agents/{agent_id}/objects/{object_id}/pin")
    ], "the guard must name the field the operation does not accept"
    forward_real, _b, _e = field_problems(features, openapi)
    assert forward_real == []
