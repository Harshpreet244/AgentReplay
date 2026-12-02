"""Record the bring-your-own agent offline, then replay it with zero live calls."""

from __future__ import annotations

import agentreplay
from agentreplay.replay import replay_mode

from . import agent, offline


def main() -> None:
    agent.HTTP_CLIENT = offline.client()
    # `lookup_order` really would raise if executed; mock it for the *recording* run only.
    agent.lookup_order = agentreplay.tool(name="lookup_order")(lambda order_id: {"status": "shipped"})

    agentreplay.init(enabled=True, api_key="ar_demo", endpoint="http://127.0.0.1:9", flush_interval=3600)
    print("recorded run  ->", agent.answer("Where is order A1?"))
    spans = agentreplay.get_recorded_spans()
    print("spans         ->", [(s.type, s.name) for s in spans])

    from agentreplay.collector import get_collector

    get_collector().clear()  # demo only: nothing to export, the endpoint above is a dead address
    agent.HTTP_CLIENT = None  # replay must not need the model, the network, or the order system
    with replay_mode([s.to_dict() for s in spans]):
        print("replayed run  ->", agent.answer("Where is order A1?"), "(0 live calls)")


if __name__ == "__main__":
    main()
