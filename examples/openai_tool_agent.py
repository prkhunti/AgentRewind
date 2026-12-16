"""A tool-using agent on the OpenAI SDK, recorded by AgentRewind.

Record (needs OPENAI_API_KEY):
    python examples/openai_tool_agent.py

Replay — same file, fully offline, no API key, $0.00:
    agentrewind replay latest -- python examples/openai_tool_agent.py
"""

from __future__ import annotations

import json
import os

from agentrewind import AgentRewind
from openai import OpenAI

rec = AgentRewind()

MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")


@rec.tool
def get_release_status(service: str) -> dict:
    """Stub tool — swap in your deploy API; replay serves the recorded result."""
    return {"service": service, "version": "4.2.0", "deployed_at": "2026-06-11T02:10Z"}


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_release_status",
            "description": "Get the currently deployed release of a service.",
            "parameters": {
                "type": "object",
                "properties": {"service": {"type": "string"}},
                "required": ["service"],
            },
        },
    }
]


def main() -> str:
    client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY", "offline-replay"))
    messages: list[dict] = [
        {"role": "user", "content": "What version of the checkout service is live right now?"}
    ]

    with rec.session("release-check") as session:
        while True:
            response = client.chat.completions.create(model=MODEL, tools=TOOLS, messages=messages)
            message = response.choices[0].message
            if not message.tool_calls:
                answer = message.content or ""
                session.set_output(answer)
                return answer

            messages.append(message.model_dump(exclude_none=True))
            for call in message.tool_calls:
                output = get_release_status(**json.loads(call.function.arguments))
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": json.dumps(output),
                    }
                )


if __name__ == "__main__":
    print(main())
