"""Read conversational text from one explicitly selected local session log."""
from __future__ import annotations

import json


def records(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def text_parts(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list) or any(
        isinstance(part, dict) and part.get("type") == "tool_result" for part in content
    ):
        return ""
    return "\n".join(part["text"] for part in content if isinstance(part, dict)
                     and part.get("type") in {"text", "input_text", "output_text"}
                     and isinstance(part.get("text"), str))


def conversation_message(entry, engine):
    if engine == "codex":
        if entry.get("type") != "response_item":
            return None
        message = entry.get("payload", {})
        if message.get("type") != "message":
            return None
    else:
        if (entry.get("type") not in {"user", "assistant"} or entry.get("isMeta")
                or entry.get("isSidechain") or entry.get("isCompactSummary")):
            return None
        message = entry.get("message", {})
    role = message.get("role")
    body = text_parts(message.get("content"))
    if role in {"user", "assistant"} and body:
        return role, body
    return None
