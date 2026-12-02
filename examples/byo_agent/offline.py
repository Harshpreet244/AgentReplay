"""Canned Anthropic Messages API responses, served through an httpx MockTransport.

Lets the example run with no API key and no network. Not part of the template you
copy -- it only exists so the demo and the test suite are self-contained.
"""

from __future__ import annotations

import json

import httpx


def _http():
    """The httpx flavour the installed anthropic SDK expects (newer releases vendor `httpx2`)."""
    from anthropic import _base_client

    return getattr(_base_client, "httpx2", None) or httpx


def _message(content: list, stop_reason: str) -> dict:
    return {
        "id": "msg_offline",
        "type": "message",
        "role": "assistant",
        "model": "claude-sonnet-4-6",
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 12, "output_tokens": 7},
    }


def transport():
    lib = _http()

    def handler(request):
        body = json.loads(request.content)
        already_looked_up = any(
            isinstance(m.get("content"), list) and any(b.get("type") == "tool_result" for b in m["content"])
            for m in body["messages"]
        )
        if already_looked_up:
            return lib.Response(200, json=_message([{"type": "text", "text": "Order A1 has shipped."}], "end_turn"))
        return lib.Response(
            200,
            json=_message(
                [{"type": "tool_use", "id": "toolu_1", "name": "lookup_order", "input": {"order_id": "A1"}}],
                "tool_use",
            ),
        )

    return lib.MockTransport(handler)


def client():
    """An HTTP client for `anthropic.Anthropic(http_client=...)` that answers from canned responses."""
    return _http().Client(transport=transport())
