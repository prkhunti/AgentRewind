"""Incident triage with a scripted default or an explicitly selected live model."""

from __future__ import annotations

import time
from typing import Any

from .providers import QWEN_MODEL, chat
from .recorder import AgentRewind, Replayed, current_session
from .schema import Run, RunMode, RunStatus
from .store import RunNotFoundError

MOCK_MODEL = "mock-triage-1"
QUESTION = "Checkout latency alerts fired overnight. What happened and what do we do?"

SYSTEM = (
    "You are an incident-triage agent. Investigate alerts with your tools, "
    "then produce a short root-cause summary and a recommended action."
)
SYSTEM_VARIANT = (
    "You are an incident-triage agent. Investigate alerts with your tools, then "
    "produce a DETAILED root-cause report with a timeline and a recommended action."
)

# Scripted LLM turns: each entry is what the mock model "decides" on that call.
_SCRIPT: list[dict[str, Any]] = [
    {
        "text": "I need to look at the firing alerts for the checkout service first.",
        "tool": {"name": "get_alerts", "kwargs": {"service": "checkout"}},
    },
    {
        "text": "P99 latency spiked at 02:14 UTC. Checking recent deploys to correlate.",
        "tool": {"name": "get_deploys", "kwargs": {"service": "checkout"}},
    },
    {
        "text": (
            "Root cause: deploy 2026-06-12T02:10Z (payments-sdk 4.2.0) immediately "
            "precedes the 02:14 P99 latency spike on checkout. Recommended action: "
            "roll back to payments-sdk 4.1.9 and re-run the latency benchmark suite."
        ),
        "tool": None,
    },
]

_VARIANT_SCRIPT: list[dict[str, Any]] = [
    _SCRIPT[0],
    _SCRIPT[1],
    {
        "text": (
            "Timeline: 02:10Z deploy of payments-sdk 4.2.0 → 02:14Z P99 spike to 2.4s "
            "→ 02:31Z error-rate alert. Root cause: payments-sdk 4.2.0 introduced "
            "synchronous retry storms. Recommended action: roll back to 4.1.9, then "
            "gate 4.2.x behind the latency benchmark suite."
        ),
        "tool": None,
    },
]


class MockLLM:
    """Deterministic scripted chat model with an Anthropic-ish response shape."""

    def __init__(self, script: list[dict[str, Any]]) -> None:
        self._script = script
        self._calls = 0

    def create(self, **request: Any) -> dict[str, Any]:
        turn = self._script[min(self._calls, len(self._script) - 1)]
        self._calls += 1
        time.sleep(0.01)  # make recorded latencies non-zero
        prompt_chars = sum(len(str(m.get("content", ""))) for m in request.get("messages", []))
        return {
            "id": f"mock-{self._calls}",
            "model": request.get("model", MOCK_MODEL),
            "text": turn["text"],
            "tool_request": turn["tool"],
            "usage": {
                "input_tokens": prompt_chars // 4,
                "output_tokens": len(turn["text"]) // 4,
            },
        }


# ── Tools (module-level fakes the decorated wrappers call into) ──────────────

_ALERTS = [
    {"at": "2026-06-12T02:14Z", "alert": "checkout p99 latency > 2s", "severity": "page"},
    {"at": "2026-06-12T02:31Z", "alert": "checkout error rate > 1%", "severity": "warn"},
]
_DEPLOYS = [
    {"at": "2026-06-12T02:10Z", "service": "checkout", "change": "payments-sdk 4.1.9 → 4.2.0"},
    {"at": "2026-06-09T18:40Z", "service": "checkout", "change": "config: pool size 32 → 64"},
]


def triage_agent(
    rec: AgentRewind,
    *,
    variant: bool = False,
    provider: str | None = None,
    model: str | None = None,
) -> str:
    """Run the five-step triage example in the active session.

    Parameters
    ----------
    rec : AgentRewind
        Active recorder.
    variant : bool
        Request the alternate incident report.
    provider : str | None
        Explicit live provider or the scripted default. Replay inherits the recording.
    model : str | None
        Model ID or local tag. Ollama defaults to Qwen.

    Returns
    -------
    str
        Final incident summary.
    """
    session = current_session()
    meta = session.run.meta if session and session.replaying else {}
    provider = provider if provider is not None else meta.get("provider", "mock")
    if model is None and provider == meta.get("provider"):
        model = meta.get("model")
    if provider == "mock" and model not in (None, MOCK_MODEL):
        raise ValueError("Select a live --provider to use --model.")
    if model is None:
        model = {"mock": MOCK_MODEL, "ollama": QWEN_MODEL}.get(provider, "")
    if session and not session.replaying:
        session.run.meta.update(provider=provider, model=model)

    @rec.tool
    def get_alerts(service: str) -> list[dict[str, str]]:
        return [a for a in _ALERTS if "checkout" in a["alert"] or service == "checkout"]

    @rec.tool
    def get_deploys(service: str) -> list[dict[str, str]]:
        return [d for d in _DEPLOYS if d["service"] == service]

    tools = {"get_alerts": get_alerts, "get_deploys": get_deploys}
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_VARIANT if variant else SYSTEM},
        {"role": "user", "content": QUESTION},
    ]

    if provider != "mock":
        # The demo controls the two read-only tools. No model output becomes executable.
        def ask(instruction: str) -> str:
            messages[-1]["content"] += "\n" + instruction
            answer = chat(rec, provider=provider, model=model, messages=messages)
            messages.append({"role": "assistant", "content": answer})
            return answer

        ask("In one sentence, explain what you will check in the alerts. Do not invent data.")
        alerts = get_alerts(service="checkout")
        messages.append({"role": "user", "content": f"Checkout alerts: {alerts}"})
        ask("Summarize what changed in one sentence before we check deployments.")
        deploys = get_deploys(service="checkout")
        messages.append({"role": "user", "content": f"Checkout deployments: {deploys}"})
        return ask("Give the requested summary and next action. Distinguish evidence from guesses.")

    mock = MockLLM(_VARIANT_SCRIPT if variant else _SCRIPT)
    for _ in range(6):  # safety bound; the script finishes in 3 turns
        response = rec.capture_llm(
            provider="mock",
            request={"model": MOCK_MODEL, "messages": messages},
            call=lambda: mock.create(model=MOCK_MODEL, messages=messages),
        )
        # .get() works on both the live dict and the Replayed wrapper.
        tool_request = response.get("tool_request")
        messages.append({"role": "assistant", "content": response.get("text")})
        if not tool_request:
            return str(response.get("text"))
        kwargs = tool_request.get("kwargs")
        if isinstance(kwargs, Replayed):
            kwargs = kwargs.model_dump()
        result = tools[str(tool_request.get("name"))](**kwargs)
        messages.append({"role": "user", "content": f"tool result: {result}"})
    raise RuntimeError("demo agent did not converge")


def record_demo(
    home: str | None = None,
    *,
    variant: bool = False,
    provider: str = "mock",
    model: str | None = None,
) -> Run:
    """Record a synthetic incident review.

    Parameters
    ----------
    home : str | None
        Cassette store directory.
    variant : bool
        Use the alternate prompt.
    provider : str
        Mock by default. Live recording requires explicit selection.
    model : str | None
        Hosted model ID or local Ollama tag.

    Returns
    -------
    Run
        Completed recording.
    """
    rec = AgentRewind(home)
    name = "incident-triage-demo" + ("-variant" if variant else "")
    with rec.record(name) as session:
        answer = triage_agent(rec, variant=variant, provider=provider, model=model)
        session.set_output(answer)
    return session.run


def replay_demo(
    home: str | None = None,
    *,
    run_ref: str = "latest",
    policy: str = "strict",
    variant: bool | None = None,
    provider: str | None = None,
    model: str | None = None,
) -> Run:
    """Replay a demo offline.

    Parameters
    ----------
    home : str | None
        Cassette store directory.
    run_ref : str
        Run ID, prefix or latest completed demo recording.
    policy : str
        Strict or lenient matching.
    variant : bool | None
        Override the recorded prompt selection.
    provider : str | None
        Override the recorded provider to test divergence.
    model : str | None
        Override the recorded model to test divergence.

    Returns
    -------
    Run
        Replay result. No provider connection is opened.
    """
    rec = AgentRewind(home)
    if run_ref == "latest":
        # A failed replay may have no steps. Keep retries on the recorded demo.
        for baseline in rec.store.list():
            if (
                baseline.mode is RunMode.RECORD
                and baseline.status is RunStatus.COMPLETED
                and baseline.name in ("incident-triage-demo", "incident-triage-demo-variant")
            ):
                run_ref = baseline.run_id
                break
        else:
            raise RunNotFoundError("No recorded demo found. Run 'agentrewind demo' first.")
    with rec.replay(run_ref, policy=policy) as session:
        if variant is None:
            variant = session.run.name == "incident-triage-demo-variant"
        answer = triage_agent(rec, variant=variant, provider=provider, model=model)
        session.set_output(answer)
    return session.run


def main() -> str:
    """Run the example as a CLI or exported test entrypoint.

    Returns
    -------
    str
        The incident summary from the selected recording or the offline script.
    """
    rec = AgentRewind()
    with rec.session("incident-triage-demo") as session:
        answer = triage_agent(rec, variant=session.run.name == "incident-triage-demo-variant")
        session.set_output(answer)
        return answer


if __name__ == "__main__":
    print(main())
