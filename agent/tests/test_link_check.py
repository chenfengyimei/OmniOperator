"""Relative Markdown link gate tests (offline)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "link_check.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("link_check", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["link_check"] = module
    spec.loader.exec_module(module)
    return module


link_check = _load_module()


def test_reports_broken_relative_link(tmp_path: Path) -> None:
    docs = tmp_path / "docs" / "v"
    docs.mkdir(parents=True)
    (docs / "a.md").write_text("# A\n\n[ok](b.md) and [bad](missing.md)\n", encoding="utf-8")
    (docs / "b.md").write_text("# B\n", encoding="utf-8")
    result = link_check.check(tmp_path, (Path("docs/v"),))
    assert result["files"] == 2
    assert len(result["problems"]) == 1
    assert "missing.md" in result["problems"][0]


def test_ignores_code_fences_and_external_links(tmp_path: Path) -> None:
    docs = tmp_path / "docs" / "v"
    docs.mkdir(parents=True)
    (docs / "a.md").write_text(
        "[site](https://example.test) [anchor](#x) [mail](mailto:a@b.test)\n\n"
        "```markdown\n[not a link](missing.md)\n```\n\n"
        "~~~\n[also ignored](missing2.md)\n~~~\n",
        encoding="utf-8",
    )
    result = link_check.check(tmp_path, (Path("docs/v"),))
    assert result["problems"] == []
    assert result["links"] == 0


def test_committed_docs_have_no_broken_links() -> None:
    result = link_check.check(REPO)
    assert result["problems"] == []
    assert result["files"] > 100
