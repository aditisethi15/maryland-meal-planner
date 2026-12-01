"""LLM client for the NRP gateway, which speaks the OpenAI chat completions format.

``run_planner`` works in Anthropic-style content blocks, so this client translates
at the boundary: the agent loop, tools and verifier don't know which provider is used.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import openai

from app.config import Settings


def to_openai_tools(tools: list[dict]) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool["description"],
                "parameters": tool["input_schema"],
            },
        }
        for tool in tools
    ]


def to_openai_messages(system: str, messages: list[dict]) -> list[dict]:
    converted: list[dict] = [{"role": "system", "content": system}]
    for message in messages:
        content = message["content"]
        if isinstance(content, str):
            converted.append({"role": message["role"], "content": content})
        elif message["role"] == "assistant":
            converted.append(_assistant_message(content))
        else:
            # A user turn holding tool results: OpenAI wants one "tool" message per result,
            # and any text the loop added (e.g. "2 turns left") as a user message after them.
            converted.extend(
                {"role": "tool", "tool_call_id": r["tool_use_id"], "content": r["content"]}
                for r in content
                if r.get("type", "tool_result") == "tool_result"
            )
            text = "\n".join(b["text"] for b in content if b.get("type") == "text")
            if text:
                converted.append({"role": "user", "content": text})
    return converted


def _assistant_message(blocks: list) -> dict:
    text = "".join(b.text for b in blocks if b.type == "text")
    message: dict[str, Any] = {"role": "assistant", "content": text or None}
    calls = [
        {
            "id": b.id,
            "type": "function",
            "function": {"name": b.name, "arguments": json.dumps(b.input)},
        }
        for b in blocks
        if b.type == "tool_use"
    ]
    if calls:
        message["tool_calls"] = calls
    return message


def _parse_arguments(raw: str | None) -> dict:
    # Malformed arguments become {} so input validation reports them back to the
    # model as a tool error, the same way as any other bad tool input.
    try:
        parsed = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def from_openai_response(response: Any) -> SimpleNamespace:
    choice = response.choices[0]
    message = choice.message
    if choice.finish_reason == "content_filter" or getattr(message, "refusal", None):
        return SimpleNamespace(content=[], stop_reason="refusal")

    blocks: list[SimpleNamespace] = []
    if message.content:
        blocks.append(SimpleNamespace(type="text", text=message.content))
    for call in message.tool_calls or []:
        blocks.append(SimpleNamespace(
            type="tool_use",
            id=call.id,
            name=call.function.name,
            input=_parse_arguments(call.function.arguments),
        ))
    return SimpleNamespace(content=blocks, stop_reason="tool_use" if message.tool_calls else "end_turn")


class NrpLLM:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = openai.OpenAI(
            api_key=settings.nrp_api_key, base_url=settings.nrp_base_url, timeout=settings.llm_timeout
        )

    def create(self, *, system: str, messages: list, tools: list) -> Any:
        extra = {}
        if self.settings.nrp_reasoning_effort.strip():
            # Sent as a raw body field so it works whatever the client library version knows about.
            extra["extra_body"] = {"reasoning_effort": self.settings.nrp_reasoning_effort.strip()}
        response = self.client.chat.completions.create(
            model=self.settings.llm_model,
            max_tokens=8000,
            messages=to_openai_messages(system, messages),
            tools=to_openai_tools(tools),
            **extra,
        )
        return from_openai_response(response)
