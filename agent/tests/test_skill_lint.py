"""Skill linter tests (offline)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "skill_lint.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("skill_lint", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["skill_lint"] = module
    spec.loader.exec_module(module)
    return module


skill_lint = _load_module()

VALID = """---
name: demo-skill
description: 演示技能
version: 1
---

# demo-skill

## When to Use（何时用）

- 演示

## Procedure（步骤）

1. 运行演示。

## Pitfalls（坑）

- 无

## Verification（验证）

- 通过
"""


def _write(root: Path, name: str, content: str = VALID) -> None:
    directory = root / "skills" / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "SKILL.md").write_text(content, encoding="utf-8")


def test_valid_skill_passes(tmp_path: Path) -> None:
    _write(tmp_path, "demo-skill")
    result = skill_lint.lint_dir(tmp_path / "skills")
    assert result["errors"] == []
    assert result["files"] == 1


def test_invalid_skill_reports_all_problems(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "wrong-name",
        "---\nname: other\ndescription: " + "长" * 61 + "\n---\n\n# x\n\n## Procedure\n\n短\n",
    )
    result = skill_lint.lint_dir(tmp_path / "skills")
    errors = "\n".join(result["errors"])
    assert "does not match directory" in errors
    assert "description" in errors
    assert "shorter than" in errors
    assert "missing sections" in errors


def test_committed_seed_skills_are_valid() -> None:
    result = skill_lint.lint_dir(REPO / "skills")
    assert result["errors"] == []
    assert result["files"] == 12
    assert "project-handoff" in result["names"]
    assert "release-candidate" in result["names"]
