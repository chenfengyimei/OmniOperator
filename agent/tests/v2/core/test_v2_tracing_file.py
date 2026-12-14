"""Opt-in JSONL span exporter tests (offline, no HTTP server)."""

from __future__ import annotations

import json

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor

from omni.adapters.tracing import FileSpanExporter


def _export(tmp_path, attrs: dict[str, object], name: str = "agent.turn") -> list[dict]:
    path = tmp_path / "nested" / "spans.jsonl"
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(FileSpanExporter(path)))
    tracer = provider.get_tracer("test")
    with tracer.start_as_current_span(name) as span:
        for key, value in attrs.items():
            span.set_attribute(key, value)
    provider.shutdown()
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_exporter_writes_safe_span_record(tmp_path) -> None:
    records = _export(tmp_path, {"omni.outcome": "ok", "http.status_code": 200})
    assert len(records) == 1
    record = records[0]
    assert record["name"] == "agent.turn"
    assert len(record["trace_id"]) == 32 and len(record["span_id"]) == 16
    assert record["parent_span_id"] is None
    assert record["duration_ms"] >= 0
    assert record["attributes"] == {"http.status_code": "200", "omni.outcome": "ok"}


def test_exporter_drops_prompt_like_attributes(tmp_path) -> None:
    records = _export(
        tmp_path,
        {
            "prompt": "secret prompt text",
            "persona": "secret persona",
            "tool.arguments": "secret arguments",
            "http.method": "POST",
        },
    )
    attributes = records[0]["attributes"]
    assert attributes == {"http.method": "POST"}
    rendered = json.dumps(records, ensure_ascii=False)
    assert "secret prompt text" not in rendered
    assert "secret persona" not in rendered
    assert "secret arguments" not in rendered


def test_exporter_creates_parent_directory(tmp_path) -> None:
    path = tmp_path / "deep" / "dir" / "spans.jsonl"
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(FileSpanExporter(path)))
    tracer = provider.get_tracer("test")
    with tracer.start_as_current_span("model.complete"):
        pass
    provider.shutdown()
    assert path.is_file() and path.stat().st_size > 0
