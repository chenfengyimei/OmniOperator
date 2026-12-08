"""A loopback-only OpenAI-compatible model for explicit OWA evaluation runs."""

from __future__ import annotations

import ipaddress
import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from omni.domain.contracts import BusinessError, Invocation, ModelReply, ToolSpec
from omni.domain.metering import wire_tools


@dataclass(frozen=True)
class LocalProfile:
    endpoint: str
    model: str
    output_tokens: int

    @classmethod
    def load(cls, path: Path) -> LocalProfile:
        if os.environ.get("OMNI_TEST_OFFLINE") == "1":
            raise ValueError("The offline test gate forbids live model evaluation")
        data = json.loads(path.read_text(encoding="utf-8"))
        url = urlsplit(data["endpoint"])
        if (
            url.scheme != "http"
            or not url.hostname
            or not ipaddress.ip_address(url.hostname).is_loopback
            or not url.port
            or url.username is not None
            or url.password is not None
            or url.path.rstrip("/") != "/v1"
            or url.query
            or url.fragment
        ):
            raise ValueError("Use an explicit loopback HTTP endpoint ending in /v1")
        if not isinstance(data["model"], str) or not data["model"].strip():
            raise ValueError("Supply the model's served name")
        output_tokens = data.get("output_tokens", 512)
        if type(output_tokens) is not int or not 1 <= output_tokens <= 2048:
            raise ValueError("output_tokens must be in 1..2048")
        return cls(data["endpoint"].rstrip("/"), data["model"], output_tokens)


class LocalModel:
    def __init__(self, profile: LocalProfile, seed: int) -> None:
        self.profile, self.seed = profile, seed

    async def complete(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[ToolSpec],
        settings: Mapping[str, Any],
    ) -> ModelReply:
        if os.environ.get("OMNI_TEST_OFFLINE") == "1":
            raise ValueError("The offline test gate forbids live model evaluation")
        request: dict[str, Any] = {
            "model": self.profile.model,
            "messages": list(messages),
            "temperature": 0,
            "seed": self.seed,
            "max_tokens": min(
                self.profile.output_tokens, int(settings["output_tokens"])
            ),
        }
        if tools:
            request["tools"] = wire_tools(tools)
        async with httpx.AsyncClient(
            trust_env=False, follow_redirects=False, timeout=120
        ) as client:
            response = await client.post(
                self.profile.endpoint + "/chat/completions", json=request
            )
            response.raise_for_status()
        return decode_reply(response.json())


def decode_reply(data: Mapping[str, Any]) -> ModelReply:
    choice = data["choices"][0]
    message = choice["message"]
    calls: list[Invocation] = []
    for call in message.get("tool_calls") or ():
        function = call["function"]
        try:
            arguments = json.loads(function["arguments"])
            if not isinstance(arguments, dict):
                raise TypeError("Tool arguments must be an object")
        except (ValueError, TypeError) as exc:
            raise BusinessError(
                "invalid_tool_arguments",
                "Model returned invalid tool arguments",
                status=502,
            ) from exc
        calls.append(Invocation(str(call["id"]), str(function["name"]), arguments))
    usage = data.get("usage") or {}
    details = usage.get("prompt_tokens_details") or {}
    return ModelReply(
        text=message.get("content") or "",
        calls=tuple(calls),
        input_tokens=usage.get("prompt_tokens"),
        output_tokens=usage.get("completion_tokens"),
        cost_micro=0,
        completion_reason=choice.get("finish_reason") or "stop",
        cached_prompt_tokens=details.get("cached_tokens"),
    )
