"""Opt-in JSONL span export for offline diagnostics.

Only an explicit allowlist of low-cardinality attributes leaves the process. Span
payloads never include message text, prompts, credentials or arbitrary tool data.

Usage (composition-level, set before starting a temporary instance):
    OMNI_TRACE_FILE=<absolute path> python -m omni --home ... serve ...
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult

ALLOWED_ATTRIBUTES = frozenset(
    {
        "omni.outcome",
        "error.type",
        "http.method",
        "http.route",
        "http.status_code",
        "request.id",
    }
)
MAX_VALUE_LENGTH = 200


def _safe_attributes(span: ReadableSpan) -> dict[str, str]:
    attributes = span.attributes or {}
    result: dict[str, str] = {}
    for name in sorted(attributes):
        if name not in ALLOWED_ATTRIBUTES and not name.startswith("omni."):
            continue
        value = attributes[name]
        rendered = value if isinstance(value, str) else str(value)
        result[name] = rendered[:MAX_VALUE_LENGTH]
    return result


class FileSpanExporter(SpanExporter):
    """Append finished spans as one JSON object per line; never raises into the process."""

    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    @property
    def path(self) -> Path:
        return self._path

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        try:
            with self._path.open("a", encoding="utf-8", newline="\n") as stream:
                for span in spans:
                    stream.write(json.dumps(record(span), ensure_ascii=False, sort_keys=True) + "\n")
        except OSError:
            return SpanExportResult.FAILURE
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None


def record(span: ReadableSpan) -> dict[str, object]:
    context = span.get_span_context()
    parent = span.parent
    return {
        "name": span.name,
        "trace_id": format(context.trace_id, "032x"),
        "span_id": format(context.span_id, "016x"),
        "parent_span_id": format(parent.span_id, "016x") if parent is not None else None,
        "start_ns": span.start_time,
        "end_ns": span.end_time,
        "duration_ms": round((span.end_time - span.start_time) / 1_000_000, 3),
        "status": span.status.status_code.name,
        "attributes": _safe_attributes(span),
    }


def install_file_exporter(provider: TracerProvider, path: Path) -> FileSpanExporter:
    exporter = FileSpanExporter(path)
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return exporter
