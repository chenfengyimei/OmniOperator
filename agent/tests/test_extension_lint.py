"""Extension example lint tests (offline; no package code is executed)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "extension_lint.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("extension_lint", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["extension_lint"] = module
    spec.loader.exec_module(module)
    return module


extension_lint = _load_module()

MANIFEST = {
    "format": "omni-python-extension-1",
    "id": "demo_ext",
    "version": "1.0",
    "entry": "plugin.py",
    "tools": [
        {
            "name": "demo",
            "description": "Demo tool.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            "writes": True,
            "timeout_s": 5,
        }
    ],
}
PLUGIN = "def invoke(name, arguments, context):\n    return {}\n"


def _extension(root: Path, name: str, manifest: dict | None = None, plugin: str = PLUGIN) -> Path:
    directory = root / name
    directory.mkdir(parents=True)
    (directory / "extension.json").write_text(json.dumps(manifest or MANIFEST), encoding="utf-8")
    (directory / "plugin.py").write_text(plugin, encoding="utf-8")
    return directory


def test_valid_extension_passes(tmp_path: Path) -> None:
    _extension(tmp_path, "demo")
    result = extension_lint.lint_dir(tmp_path)
    assert result["errors"] == []
    assert result["count"] == 1
    assert result["extensions"][0]["tools"] == ["demo"]


def test_invalid_manifest_and_missing_invoke_are_reported(tmp_path: Path) -> None:
    _extension(tmp_path, "bad-manifest", manifest={**MANIFEST, "format": "wrong"})
    _extension(tmp_path, "no-invoke", plugin="def other():\n    pass\n")
    result = extension_lint.lint_dir(tmp_path)
    errors = "\n".join(result["errors"])
    assert "invalid manifest" in errors
    assert "must define a top-level invoke" in errors


def test_missing_entry_is_reported(tmp_path: Path) -> None:
    directory = tmp_path / "missing"
    directory.mkdir()
    (directory / "extension.json").write_text(json.dumps(MANIFEST), encoding="utf-8")
    result = extension_lint.lint_dir(tmp_path)
    assert any("is missing" in error for error in result["errors"])


def test_committed_examples_are_valid() -> None:
    result = extension_lint.lint_dir(REPO / "agent" / "examples" / "extensions")
    assert result["errors"] == []
    ids = {item["id"] for item in result["extensions"]}
    assert {"text_summary", "line_count"} <= ids


def test_line_count_example_returns_deterministic_counts() -> None:
    import importlib.util

    plugin_path = REPO / "agent" / "examples" / "extensions" / "line-count" / "plugin.py"
    spec = importlib.util.spec_from_file_location("line_count_plugin", plugin_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = module.invoke("line_count", {"text": "第一行\n\n第二行\n"}, {})
    assert result["status"] == "ok"
    assert result["effect"] == "none"
    assert result["data"] == {"lines": 3, "nonempty_lines": 2, "characters": 9}
