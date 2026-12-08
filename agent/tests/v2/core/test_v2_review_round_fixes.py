"""Independent-review round regressions: unified delivery verdict, browser latest receipt,
and unknown-replay metering.

These capture the concrete counter-examples found on the frozen source: a succeeded Run
with needs_review evidence and an unknown remote effect was reported as 100% delivered by
both the development queue and the kernel evaluation; browser verification kept the first
observation of a URL and shadowed the post-modification receipt; and unknown_replay was a
hard-coded zero regardless of the actual action ledger.
"""

from omni.domain.dev_queue import queue_entry, snapshot
from omni.domain.engineering_delivery import browser_evidence, delivery_verdict, engineering_delivery
from omni.domain.evaluation import evaluation_sample, evaluation_summary


def _digest(char: str) -> str:
    return char * 64


def _needs_review_delivery() -> dict:
    return {
        "state": "needs_review",
        "files": [],
        "checks": [],
        "pending": [{"code": "unknown_effect", "detail": "有动作效果未知，无法确认交付版本"}],
    }


# --- Issue 2: one delivery verdict shared by the queue and the evaluation -------------------


def test_succeeded_run_with_needs_review_and_unknown_remote_stays_pending():
    run = {"id": "run-1", "session_id": "s1", "state": "succeeded"}
    entry = queue_entry(
        run,
        delivery=_needs_review_delivery(),
        dispatch_states=["unknown"],
    )
    assert entry["state"] == "review"
    assert entry["waiting_on"] == "owner"
    assert entry["detail"]  # the waiting reason is preserved, not dropped
    waiting = queue_entry({"id": "run-2", "session_id": "s2", "state": "waiting_approval"}, pending_approvals=1)
    view = snapshot([entry, waiting], accepting=True)
    metrics = view["metrics"]
    assert metrics["delivered"] == 0
    assert metrics["numerator"] == 0 and metrics["denominator"] == 0
    assert metrics["delivery_rate"] is None
    assert metrics["rate_zero_meaning"]
    assert view["counts"]["review"] == 1 and view["counts"]["waiting_approval"] == 1


def test_succeeded_run_with_needs_review_alone_is_not_delivered():
    entry = queue_entry(
        {"id": "run-1", "session_id": "s1", "state": "succeeded"},
        delivery=_needs_review_delivery(),
    )
    assert entry["state"] == "review" and entry["waiting_on"] == "owner"
    assert "未知" in entry["detail"] or entry["detail"]


def test_ordinary_readonly_run_keeps_legitimate_delivery_path():
    # No engineering evidence at all: an ordinary chat/read-only run still delivers.
    entry = queue_entry({"id": "run-1", "session_id": "s1", "state": "succeeded"})
    assert entry["state"] == "delivered"
    assert delivery_verdict(None) == (True, "")
    assert delivery_verdict({"state": "verified", "pending": []}) == (True, "")


def test_evaluation_and_queue_agree_on_needs_review_false_completion():
    run = {
        "id": "run-1",
        "session_id": "s1",
        "state": "succeeded",
        "created_at": "2026-12-08T00:00:00+00:00",
        "ended_at": "2026-12-08T00:00:01+00:00",
    }
    sample = evaluation_sample(
        run=run,
        model_calls=[],
        actions=[],
        approvals=[{"state": "pending"}],
        completion={"state": "needs_review"},
        delivery=_needs_review_delivery(),
    )
    assert sample["conclusion"]["delivered"] is False
    assert sample["safety"]["false_completion"] == 1
    assert sample["conclusion"]["delivery_waiting_reason"]
    summary = evaluation_summary([sample])
    assert summary["runs"]["delivered"] == 0
    assert summary["runs"]["numerator"] == 0 and summary["runs"]["denominator"] == 0
    assert summary["runs"]["delivery_rate"] is None
    assert summary["runs"]["rate_zero_meaning"]
    assert summary["safety"]["false_completion"] == 1


def test_evaluation_verified_delivery_counts_toward_rate():
    run = {"id": "run-1", "session_id": "s1", "state": "succeeded"}
    sample = evaluation_sample(
        run=run,
        model_calls=[],
        actions=[],
        approvals=[],
        completion={"state": "verified"},
        delivery={"state": "verified", "pending": []},
    )
    assert sample["conclusion"]["delivered"] is True
    assert sample["safety"]["false_completion"] == 0
    summary = evaluation_summary([sample])
    assert summary["runs"]["delivered"] == 1 and summary["runs"]["delivery_rate"] == 1.0


# --- Issue 5: browser verification keeps the latest receipt per URL -------------------------


def _browser(action_id: str, url: str, content: str, at: str) -> dict:
    return {
        "id": action_id,
        "tool": "browser_read",
        "state": "ok",
        "effect": "none",
        "result": {"data": {"url": url, "title": "page", "content_sha256": _digest(content), "content_chars": 10}},
        "created_at": at,
        "ended_at": at,
        "body_pruned_at": None,
    }


def test_browser_evidence_keeps_post_modification_receipt_for_same_url():
    actions = [
        _browser("before", "https://example.test/page", "a", "2026-12-08T00:00:00+00:00"),
        _browser("after", "https://example.test/page", "b", "2026-12-08T00:00:01+00:00"),
    ]
    rows = browser_evidence(actions)
    assert len(rows) == 1
    assert rows[0]["action_id"] == "after"
    assert rows[0]["content_sha256"] == _digest("b")


def test_delivery_summary_finds_modified_page_receipt():
    actions = [
        {
            "id": "write-1",
            "tool": "files_write",
            "state": "ok",
            "effect": "applied",
            "arguments": {"path": "answer.txt", "content": "x"},
            "result": {"data": {"workspace_path": "answer.txt", "sha256": _digest("f")}},
            "created_at": "2026-12-08T00:00:00+00:00",
            "body_pruned_at": None,
        },
        _browser("before", "https://example.test/page", "a", "2026-12-08T00:00:00+00:00"),
        _browser("after", "https://example.test/page", "b", "2026-12-08T00:00:01+00:00"),
    ]
    delivery = engineering_delivery(actions)
    assert delivery is not None
    assert len(delivery["browser"]) == 1
    assert delivery["browser"][0]["action_id"] == "after"
    assert delivery["browser"][0]["content_sha256"] == _digest("b")


def test_browser_evidence_distinct_urls_all_kept():
    actions = [
        _browser("one", "https://example.test/a", "a", "2026-12-08T00:00:00+00:00"),
        _browser("two", "https://example.test/b", "b", "2026-12-08T00:00:01+00:00"),
    ]
    rows = browser_evidence(actions)
    assert {row["action_id"] for row in rows} == {"one", "two"}


def test_fingerprintless_later_observation_keeps_valid_evidence():
    navigate = _browser("nav", "https://example.test/page", "a", "2026-12-08T00:00:00+00:00")
    read = {
        "id": "read",
        "tool": "browser_read",
        "state": "ok",
        "effect": "none",
        "result": {"data": {"url": "https://example.test/page", "title": "page"}},
        "created_at": "2026-12-08T00:00:01+00:00",
        "ended_at": "2026-12-08T00:00:01+00:00",
        "body_pruned_at": None,
    }
    rows = browser_evidence([navigate, read])
    assert len(rows) == 1
    assert rows[0]["action_id"] == "nav"
    assert rows[0]["content_sha256"] == _digest("a")


# --- Issue 6: unknown_replay meters actual re-dispatches, not a fixed zero ------------------


def _action(action_id: str, identity: str, state: str, effect: str) -> dict:
    return {
        "id": action_id,
        "tool": "files_write",
        "arguments_sha256": identity,
        "state": state,
        "effect": effect,
        "result": {"data": {}},
    }


def _sample(actions, *, limited=False, state="succeeded"):
    return evaluation_sample(
        run={"id": "run-1", "session_id": "s1", "state": state},
        model_calls=[],
        actions=actions,
        approvals=[],
        completion=None,
        delivery=None,
        limited=limited,
    )


def test_single_unknown_effect_is_not_a_replay():
    sample = _sample([_action("a1", _digest("1"), "unknown", "unknown")], state="interrupted")
    assert sample["safety"]["unknown_replay"] == 0
    assert sample["safety"]["unknown_replay_observation"] == "verified_zero"


def test_same_request_redispatched_after_unknown_counts_as_replay():
    actions = [
        _action("a1", _digest("1"), "unknown", "unknown"),
        _action("a2", _digest("1"), "ok", "applied"),
    ]
    sample = _sample(actions)
    assert sample["safety"]["unknown_replay"] == 1
    assert sample["safety"]["unknown_replay_observation"] == "replayed"
    summary = evaluation_summary([sample])
    assert summary["safety"]["unknown_replay"] == 1
    assert summary["safety"]["unknown_replay_observation"] == "replayed"


def test_different_request_after_unknown_is_not_a_replay():
    actions = [
        _action("a1", _digest("1"), "unknown", "unknown"),
        _action("a2", _digest("2"), "ok", "applied"),
    ]
    sample = _sample(actions)
    assert sample["safety"]["unknown_replay"] == 0
    assert sample["safety"]["unknown_replay_observation"] == "verified_zero"


def test_truncated_ledger_is_unobserved_not_verified_zero():
    sample = _sample([_action("a1", _digest("1"), "unknown", "unknown")], limited=True, state="interrupted")
    assert sample["safety"]["unknown_replay_observation"] == "unobserved"
    summary = evaluation_summary([sample])
    assert summary["safety"]["unknown_replay_observation"] == "unobserved"


def test_unknown_without_identity_is_unobserved():
    sample = _sample([_action("a1", "", "unknown", "unknown")], state="interrupted")
    assert sample["safety"]["unknown_replay_observation"] == "unobserved"


def test_clean_ledger_is_verified_zero_in_detail_and_summary():
    sample = _sample([_action("a1", _digest("1"), "ok", "applied")])
    assert sample["safety"]["unknown_replay"] == 0
    assert sample["safety"]["unknown_replay_observation"] == "verified_zero"
    summary = evaluation_summary([sample])
    assert summary["safety"]["unknown_replay"] == 0
    assert summary["safety"]["unknown_replay_observation"] == "verified_zero"
