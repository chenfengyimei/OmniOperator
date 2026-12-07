"""DEV-05.1 plan rules: repository copies and pending-patch verification bindings."""

import pytest

from omni.domain.contracts import BusinessError
from omni.domain.omniweave import (
    REPO_READ_TOOLS,
    REPO_WORKER_TOOLS,
    WORKER_PROFILES,
    RepoBinding,
    checked_plan,
    checked_repo,
)


def task(key, **extra):
    return {"key": key, "goal": f"{key} goal", **extra}


def _error(code, value):
    with pytest.raises(BusinessError) as raised:
        checked_plan({"tasks": value}, 10_000)
    assert raised.value.code == code
    return raised.value


def test_coding_copy_and_verification_binding_are_planned():
    tasks = checked_plan(
        {
            "tasks": [
                task("alpha", profile="coding", repo={"base": "HEAD~1", "paths": ["src/a.py"]}),
                task("beta", profile="coding", repo={"base": "HEAD~1"}),
                task(
                    "verify",
                    profile="verification",
                    depends_on=["alpha", "beta"],
                    verifies=["alpha", "beta"],
                ),
            ]
        },
        10_000,
    )
    by_key = {item.key: item for item in tasks}
    assert by_key["alpha"].repo == RepoBinding("HEAD~1", ("src/a.py",))
    assert by_key["beta"].repo == RepoBinding("HEAD~1", ())
    assert by_key["verify"].verifies == ("alpha", "beta")
    assert by_key["verify"].needs == ("alpha", "beta")


def test_repository_binding_rejects_unsafe_or_unspecified_paths():
    assert checked_repo({}) == RepoBinding("HEAD", ())
    assert checked_repo({"paths": ["src/a.py"]}) == RepoBinding("HEAD", ("src/a.py",))
    assert checked_repo({"base": "HEAD", "paths": ["src/a.py", "src/a.py"]}) == RepoBinding("HEAD", ("src/a.py",))
    for value in (
        {"base": "--upload-pack=x"},
        {"base": "main"},
        {"base": "HEAD", "paths": ["../outside"]},
        {"base": "HEAD", "paths": ["/etc/passwd"]},
        {"base": "HEAD", "paths": ["a"] * 9},
        {"base": "HEAD", "extra": True},
    ):
        with pytest.raises(BusinessError) as raised:
            checked_repo(value)
        assert raised.value.code == "owa_repo_binding_invalid", value


def test_repository_copy_is_limited_to_fresh_coding_profiles():
    _error("owa_repo_binding_invalid", [task("research", profile="research", repo={"base": "HEAD"})])
    _error("owa_repo_binding_invalid", [task("verify", profile="verification", repo={"base": "HEAD"})])
    _error(
        "owa_repo_binding_invalid",
        [task("alpha", profile="coding", reuse={"task_key": "alpha", "goal_version": 1}, repo={"base": "HEAD"})],
    )


def test_verification_binding_requires_a_pending_coding_copy():
    _error(
        "owa_verify_target_invalid",
        [
            task("alpha", profile="coding"),
            task("verify", profile="verification", depends_on=["alpha"], verifies=["alpha"]),
        ],
    )
    _error(
        "owa_plan_invalid",
        [
            task("alpha", profile="coding", repo={"base": "HEAD"}),
            task("verify", profile="verification", verifies=["alpha"]),
        ],
    )
    _error(
        "owa_verify_target_invalid",
        [
            task("alpha", profile="coding", repo={"base": "HEAD~1"}),
            task("beta", profile="coding", repo={"base": "HEAD"}),
            task("verify", profile="verification", depends_on=["alpha", "beta"], verifies=["alpha", "beta"]),
        ],
    )
    _error(
        "owa_verify_target_invalid",
        [
            task("alpha", profile="coding", repo={"base": "HEAD"}),
            task("beta", profile="coding"),
            task("verify", profile="verification", depends_on=["alpha", "beta"], verifies=["beta"]),
        ],
    )
    # Only a verification task can bind pending patches.
    _error(
        "owa_plan_invalid",
        [
            task("alpha", profile="coding", repo={"base": "HEAD"}),
            task("beta", profile="coding", depends_on=["alpha"], verifies=["alpha"]),
        ],
    )


def test_profile_tools_keep_verification_read_only():
    coding = WORKER_PROFILES["coding"]
    verification = WORKER_PROFILES["verification"]
    research = WORKER_PROFILES["research"]
    assert set(REPO_WORKER_TOOLS) <= set(coding.tools)
    assert set(REPO_READ_TOOLS) <= set(verification.tools)
    assert "files_write" not in verification.tools
    assert "repo_apply_patch" not in verification.tools
    assert not set(REPO_WORKER_TOOLS) & set(research.tools)
    assert not set(REPO_READ_TOOLS) & set(research.tools)
    tasks = checked_plan(
        {
            "tasks": [
                task(
                    "alpha",
                    profile="coding",
                    repo={"base": "HEAD"},
                    tools=["files_write", "repo_status", "repo_diff", "repo_apply_patch"],
                )
            ]
        },
        10_000,
    )
    assert "repo_apply_patch" in tasks[0].tools
    _error(
        "owa_profile_tool_not_authorized",
        [task("alpha", profile="verification", depends_on=[], tools=["repo_apply_patch"])],
    )
    _error(
        "owa_profile_tool_not_authorized",
        [task("alpha", profile="research", tools=["files_write"])],
    )
