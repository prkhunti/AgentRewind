"""A real tool-using agent on the Anthropic SDK, recorded by AgentRewind.

Record (needs ANTHROPIC_API_KEY):
    python examples/anthropic_tool_agent.py

Replay — same file, fully offline, no API key, $0.00:
    agentrewind replay latest -- python examples/anthropic_tool_agent.py
"""

from __future__ import annotations

import json
import os

from agentrewind import AgentRewind
from anthropic import Anthropic

rec = AgentRewind()

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")


@rec.tool
def get_weather(city: str) -> dict:
    """Stub tool — swap in a real weather API; replay serves the recorded result."""
    return {"city": city, "temp_c": 23, "wind_kmh": 14, "conditions": "clear"}


TOOLS = [
    {
        "name": "get_weather",
        "description": "Get the current weather for a city.",
        "input_schema": {
            "type": "object",
            "properties": {"city": {"type": "string"}},
            "required": ["city"],
        },
    }
]


def main() -> str:
    # The fallback key keeps the SDK constructable during offline replay,
    # where no request ever reaches the network.
    client = Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", "offline-replay"))
    messages: list[dict] = [
        {"role": "user", "content": "Should I bike to work in Amsterdam today?"}
    ]

    with rec.session("bike-or-not") as session:
        while True:
            response = client.messages.create(
                model=MODEL, max_tokens=512, tools=TOOLS, messages=messages
            )
            if response.stop_reason != "tool_use":
                answer = "".join(b.text for b in response.content if b.type == "text")
                session.set_output(answer)
                return answer

            messages.append(
                {"role": "assistant", "content": [b.model_dump() for b in response.content]}
            )
            results = []
            for block in response.content:
                if block.type == "tool_use":
                    output = get_weather(**block.input)
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": json.dumps(output),
                        }
                    )
            messages.append({"role": "user", "content": results})


if __name__ == "__main__":
    print(main())
