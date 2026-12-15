"""Count lines and characters of supplied text for the OmniOperator extension host."""

import json


def invoke(name, arguments, context):
    text = arguments["text"]
    lines = text.splitlines()
    data = {
        "lines": len(lines),
        "nonempty_lines": len([line for line in lines if line.strip()]),
        "characters": len(text),
    }
    return {
        "status": "ok",
        "text": json.dumps(data, ensure_ascii=False),
        "data": data,
        "effect": "none",
        "error_code": "",
        "retryable": False,
        "verification": "Counted the supplied text locally",
        "artifacts": [],
    }
