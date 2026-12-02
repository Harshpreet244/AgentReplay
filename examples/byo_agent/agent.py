"""A bring-your-own-agent template: a small support agent on the plain Anthropic SDK.

This is deliberately NOT written for AgentReplay: it is an ordinary tool-calling
loop. Plugging it in took exactly two lines, both marked `# <-- agentreplay`:

    * `agentreplay.init()` once at start-up (records every LLM call), and
    * `@agentreplay.tool` on each tool (records it, and lets replay mock it so a
      replay/regression test NEVER touches the real order system).

Run it offline (canned model responses, no API key, nothing sent anywhere):

    python -m examples.byo_agent.demo
"""

from __future__ import annotations

from typing import Any, Optional

import anthropic

import agentreplay  # <-- agentreplay

MODEL = "claude-sonnet-4-6"
MAX_TURNS = 6

# Tests/demos inject an httpx client with a canned transport; production leaves this None.
HTTP_CLIENT: Optional[Any] = None


@agentreplay.tool  # <-- agentreplay
def lookup_order(order_id: str) -> dict:
    """The real system of record. Under replay this body never runs."""
    raise RuntimeError("lookup_order hit the real order system")


TOOLS = [
    {
        "name": "lookup_order",
        "description": "Look up an order's shipping status by id.",
        "input_schema": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}},
            "required": ["order_id"],
        },
    }
]


def answer(question: str) -> str:
    client = anthropic.Anthropic(api_key="sk-ant-placeholder", http_client=HTTP_CLIENT)
    messages: list = [{"role": "user", "content": question}]
    for _ in range(MAX_TURNS):
        response = client.messages.create(model=MODEL, max_tokens=512, tools=TOOLS, messages=messages)
        if response.stop_reason != "tool_use":
            return "".join(b.text for b in response.content if b.type == "text")
        messages.append({"role": "assistant", "content": [b.model_dump() for b in response.content]})
        results = []
        for block in response.content:
            if block.type == "tool_use":
                results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": str(lookup_order(**block.input))}
                )
        messages.append({"role": "user", "content": results})
    return "gave up"


def run() -> str:
    """Zero-argument entrypoint for `agentreplay replay --entrypoint examples.byo_agent.agent:run`."""
    agentreplay.init()  # <-- agentreplay  (reads AGENTREPLAY_API_KEY; replay/tests suppress live export)
    return answer("Where is order A1?")
