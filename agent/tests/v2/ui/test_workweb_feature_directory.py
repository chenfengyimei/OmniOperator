"""WorkWeb 功能目录的覆盖守卫。

W01.1 交付两样东西：一份可被导航复用的目录数据（``WorkWeb/ui/feature-directory.json``）
和这份守卫。守卫只读当前实例的 OpenAPI、旧工作台导航和 ``docs/v/features.json``，
不修改任何分母；旧清单的分母另外由 ``agent/tests/v2/core/test_v2_business_inventory.py``
双向守着。

分母有三个来源：旧 V2 导航的 26 个页面、``docs/v/features.json`` 中 28 个 V2 功能域，
以及页外用户能力表里的 7 个域。目录把三者摊平成「一个用户意图或一个协议消费者」
一条记录，每条带固定 ID、中文名、分组、别名、来源、公开可用条件、当前可走的目标
和动作清单。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from omni_test_support.paths import REPOSITORY_ROOT as REPOSITORY_ROOT

from omni.composition.http import http_app

ROOT = REPOSITORY_ROOT
DIRECTORY_PATH = ROOT / "WorkWeb/ui/feature-directory.json"
MODULE_PATH = ROOT / "WorkWeb/ui/feature-directory.js"
WORKBENCH_ENTRY = ROOT / "WorkWeb/ui/app.js"
V2_INDEX = ROOT / "web/ui/v2/index.html"
OLD_INVENTORY = ROOT / "docs/v/reference/V2_BUSINESS_INVENTORY.md"
FEATURES = ROOT / "docs/v/features.json"
API_MAP = ROOT / "docs/v/WORKWEB_API_MAP.md"

REACH_VALUES = {
    "native",
    "readonly",
    "legacy",
    "missing_control",
    "missing_contract",
    "offline",
}
CONTRACT_TYPES = {"http", "local", "offline", "roundtrip", "protocol"}
SOURCE_KINDS = {"v2_page", "v2_domain", "off_page"}


# ---------------------------------------------------------------- 读取源数据


def feature_directory() -> dict:
    """The published catalog, parsed."""
    return json.loads(DIRECTORY_PATH.read_text(encoding="utf-8"))


def v2_pages() -> set[str]:
    """Page ids of the old V2 workbench navigation."""
    html = V2_INDEX.read_text(encoding="utf-8")
    return set(re.findall(r'data-page="([a-z-]+)"', html))


def old_inventory_pages() -> set[str]:
    """Page ids documented by the old business inventory."""
    rows = set()
    for line in OLD_INVENTORY.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\| `([a-z-]+)` \| ([^|]+)\| ([^|]+)\|", line)
        if match:
            rows.add(match.group(1))
    return rows


def v2_domains() -> set[str]:
    """Function domains declared as V2 in the feature registry."""
    records = json.loads(FEATURES.read_text(encoding="utf-8"))
    return {record["id"] for record in records if record.get("version") == "V2"}


def source_refs(features: list[dict], kind: str) -> set[str]:
    """Every source reference of one kind."""
    return {source["ref"] for feature in features for source in feature["sources"] if source["kind"] == kind}


def missing_owners(features: list[dict], kind: str, expected: set[str]) -> list[str]:
    """The expected references that no feature claims.

    This is the function the guard is built on: delete one mapping from a copy of
    the catalog and it names the identifier that lost its owner.
    """
    covered = source_refs(features, kind)
    return sorted(expected - covered)


def http_contracts(features: list[dict]) -> list[tuple[str, str, str, str]]:
    """Every HTTP action as (feature id, action name, method, path)."""
    rows = []
    for feature in features:
        for action in feature["actions"]:
            contract = action["contract"]
            if contract["type"] == "http":
                rows.append((feature["id"], action["name"], contract["method"], contract["path"]))
    return rows


def client_source() -> str:
    """Follow the modules used by the WorkWeb entry, including lazy owner controls."""
    imports = re.compile(r"""(?:\bfrom\s+|\bimport\(\s*)["']([^"']+\.js)(?:\?[^"']+)?["']""")
    pending = [WORKBENCH_ENTRY]
    visited = set()
    source = []
    while pending:
        path = pending.pop().resolve()
        if path in visited:
            continue
        visited.add(path)
        data = path.read_text(encoding="utf-8")
        source.append(data)
        for module in imports.findall(data):
            if module.startswith("/assets/"):
                pending.append(ROOT / "web" / module.removeprefix("/assets/"))
            elif module.startswith(("./", "../")):
                pending.append(path.parent / module)
    return "\n".join(source)


def api_map_called() -> set[tuple[str, str]]:
    """The operations the逐接口对照表 records as already called."""
    rows = set()
    for line in API_MAP.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\| `([A-Z]+) (/[^`]+)` \| 已调用 \|", line)
        if match:
            rows.add((match.group(1), match.group(2)))
    return rows


def scope_remainder(path: str) -> str:
    """The part of an instance path that the client has to spell out."""
    for prefix in ("/api/v1/agents/{agent_id}", "/api/v1"):
        if path.startswith(prefix):
            rest = path[len(prefix) :]
            return rest if rest else "/agents"
    return path


def client_pattern(path: str) -> re.Pattern[str]:
    """A pattern for the path as the client has to write it."""
    rest = scope_remainder(path)
    pieces = []
    for part in rest.split("/"):
        if not part:
            continue
        pieces.append(r".{0,120}?" if part.startswith("{") else re.escape(part))
    return re.compile("/" + "/".join(pieces), re.S)


@pytest.fixture(scope="module")
def openapi_operations() -> set[tuple[str, str]]:
    """The methods and paths the current instance really serves."""
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as tmp:
        paths = http_app(Path(tmp)).openapi()["paths"]
    return {(method.upper(), path) for path, spec in paths.items() for method in spec}


# ------------------------------------------------------------------ 守卫用例


def test_the_catalog_declares_the_eight_groups_and_a_bounded_vocabulary():
    directory = feature_directory()
    groups = directory["groups"]
    assert [group["name"] for group in groups] == [
        "会话与协作",
        "知识与人物",
        "文件与媒体",
        "工具与扩展",
        "渠道与自动化",
        "设备与终端",
        "空间与设置",
        "运维",
    ]
    assert {value["id"] for value in directory["reach_values"]} == REACH_VALUES
    assert {group["id"] for group in groups} == {feature["group"] for feature in directory["features"]}
    for domain in directory["off_page_domains"]:
        assert domain["name"] and domain["source"]


def test_feature_ids_are_unique_and_anchors_are_stable():
    features = feature_directory()["features"]
    ids = [feature["id"] for feature in features]
    assert len(ids) == len(set(ids)), f"duplicate feature ids: {sorted({i for i in ids if ids.count(i) > 1})}"
    anchors = [feature["anchor"] for feature in features]
    assert len(anchors) == len(set(anchors)), "two features share one anchor"
    for feature in features:
        assert feature["anchor"] == f"#feature={feature['id']}"
    pages = [feature["page_anchor"] for feature in features if feature.get("page_anchor")]
    assert len(pages) == len(set(pages)), "two features claim the same page anchor"
    assert len(pages) == len(v2_pages())


def test_every_v2_page_has_a_directory_owner():
    features = feature_directory()["features"]
    missing = missing_owners(features, "v2_page", v2_pages())
    assert not missing, f"V2 pages without a directory entry: {missing}"


def test_every_v2_function_domain_has_a_directory_owner():
    features = feature_directory()["features"]
    missing = missing_owners(features, "v2_domain", v2_domains())
    assert not missing, f"V2 function domains without a directory entry: {missing}"


def test_every_off_page_domain_has_a_directory_owner():
    directory = feature_directory()
    expected = {domain["id"] for domain in directory["off_page_domains"]}
    missing = missing_owners(directory["features"], "off_page", expected)
    assert not missing, f"off-page user domains without a directory entry: {missing}"


def test_the_old_inventory_denominator_still_matches_the_navigation():
    pages = v2_pages()
    assert old_inventory_pages() == pages, "the old inventory denominator drifted from the navigation"


def test_every_feature_declares_the_fields_the_plan_requires():
    for feature in feature_directory()["features"]:
        assert feature["name"], f"{feature['id']} has no Chinese name"
        assert feature["aliases"], f"{feature['id']} has no search alias"
        assert feature["availability"], f"{feature['id']} has no availability condition"
        assert feature["target"], f"{feature['id']} has no reachable target"
        assert feature["card"], f"{feature['id']} has no development card"
        assert feature["reach"] in REACH_VALUES, f"{feature['id']} uses an unknown reach"
        assert feature["sources"], f"{feature['id']} has no source"
        for source in feature["sources"]:
            assert source["kind"] in SOURCE_KINDS, f"{feature['id']} has an unknown source kind"
            assert source["ref"]
        assert feature["actions"], f"{feature['id']} has no action list"


def test_every_http_action_matches_a_real_method_and_path(openapi_operations):
    unknown = []
    for feature_id, action_name, method, path in http_contracts(feature_directory()["features"]):
        if (method.upper(), path) not in openapi_operations:
            unknown.append((method.upper(), path, feature_id, action_name))
    if unknown:
        for method, path, feature_id, action_name in unknown:
            print(f"未知端点 {method} {path} —— {feature_id} / {action_name}")
    assert not unknown, "the catalog points at endpoints the instance does not serve"


def test_protocol_routes_are_documented_outside_the_schema():
    api_map = API_MAP.read_text(encoding="utf-8")
    for feature in feature_directory()["features"]:
        for action in feature["actions"]:
            contract = action["contract"]
            if contract["type"] != "protocol":
                continue
            assert contract["route"] in api_map, f"{feature['id']} uses an undocumented protocol route"
            assert contract["consumer"], f"{feature['id']} does not say who consumes the protocol route"


def test_native_features_only_use_operations_the_client_already_calls():
    called = api_map_called()
    source = client_source()
    problems = []
    for feature in feature_directory()["features"]:
        if feature["reach"] != "native":
            continue
        for action in feature["actions"]:
            contract = action["contract"]
            if contract["type"] != "http":
                continue
            key = (contract["method"].upper(), contract["path"])
            if key not in called:
                problems.append(("对照表未登记为已调用", feature["id"], key))
            if not client_pattern(contract["path"]).search(source):
                problems.append(("客户端没有这个路径", feature["id"], key))
    assert not problems, f"native entries without a real client call: {problems}"


def test_local_offline_and_roundtrip_items_declare_an_explicit_contract():
    for feature in feature_directory()["features"]:
        for action in feature["actions"]:
            contract = action["contract"]
            kind = contract["type"]
            assert kind in CONTRACT_TYPES, f"{feature['id']} uses an unknown contract type {kind}"
            if kind == "http":
                assert contract["method"] and contract["path"]
                assert action.get("readback"), f"{feature['id']} has no readback for a real call"
            elif kind == "local":
                assert contract["storage"], f"{feature['id']} does not say where the local state lives"
                assert contract.get("behavior") or contract.get("key"), f"{feature['id']} has no local behaviour"
            elif kind == "offline":
                assert contract["command"], f"{feature['id']} has no command"
                assert contract["result"], f"{feature['id']} does not say where the result is read"
            elif kind == "roundtrip":
                assert contract["tools"], f"{feature['id']} lists no round-trip tools"
                assert contract.get("gap"), f"{feature['id']} does not record the contract gap"


def test_the_same_route_keeps_different_intents_apart():
    features = {feature["id"]: feature for feature in feature_directory()["features"]}
    daily = features["schedules.create_daily"]
    interval = features["schedules.create_interval"]
    assert daily["actions"][0]["contract"]["path"] == interval["actions"][0]["contract"]["path"]
    assert daily["id"] != interval["id"]
    assert daily["actions"][0]["fields"] != interval["actions"][0]["fields"]
    for intent in ("skills.create", "skills.import", "skills.enable", "skills.rollback", "skills.export"):
        assert intent in features, f"the skill page must split off {intent}"


def test_the_guard_names_the_missing_id_when_a_skill_mapping_is_removed():
    features = feature_directory()["features"]
    broken = [
        {**feature, "sources": [s for s in feature["sources"] if s["kind"] != "v2_page" or s["ref"] != "skills"]}
        for feature in features
    ]
    missing = missing_owners(broken, "v2_page", v2_pages())
    assert missing == ["skills"], "the guard must point at the page that lost its owner"
    assert missing_owners(features, "v2_page", v2_pages()) == []


def test_the_catalog_carries_no_instance_identifiers_or_secrets():
    text = DIRECTORY_PATH.read_text(encoding="utf-8")
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", text)
    assert "sk-" not in text
    assert "Bearer" not in text
    for feature in feature_directory()["features"]:
        for action in feature["actions"]:
            contract = action["contract"]
            if contract["type"] == "local":
                assert "token" not in json.dumps(contract).lower()


def test_the_javascript_module_reads_the_same_catalog():
    source = MODULE_PATH.read_text(encoding="utf-8")
    assert 'from "./feature-directory.json' in source
    assert 'with { type: "json" }' in source
    directory = feature_directory()
    assert f'"version": {directory["version"]}' in DIRECTORY_PATH.read_text(encoding="utf-8")


def test_the_catalog_baseline_matches_the_current_sources(openapi_operations):
    baseline = feature_directory()["baseline"]
    assert baseline["v2_pages"] == len(v2_pages())
    assert baseline["v2_domains"] == len(v2_domains())
    assert baseline["openapi_operations"] == len(openapi_operations)
    assert baseline["openapi_paths"] == len({path for _, path in openapi_operations})
