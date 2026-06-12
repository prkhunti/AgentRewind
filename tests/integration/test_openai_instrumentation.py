"""OpenAI SDK instrumentation, including stream=True record/replay."""

from __future__ import annotations

import json

import pytest

openai = pytest.importorskip("openai")
httpx = pytest.importorskip("httpx")

from agentrewind import AgentRewind  # noqa: E402

COMPLETION_BODY = {
    "id": "chatcmpl-1",
    "object": "chat.completion",
    "created": 1765000000,
    "model": "gpt-test-1",
    "choices": [
        {
            "index": 0,
            "message": {"role": "assistant", "content": "roll back the deploy"},
            "finish_reason": "stop",
        }
    ],
    "usage": {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13},
}

CHUNKS = [
    {
        "id": "chatcmpl-1",
        "object": "chat.completion.chunk",
        "created": 1765000000,
        "model": "gpt-test-1",
        "choices": [
            {
                "index": 0,
                "delta": {"role": "assistant", "content": "roll "},
                "finish_reason": None,
            }
        ],
    },
    {
        "id": "chatcmpl-1",
        "object": "chat.completion.chunk",
        "created": 1765000000,
        "model": "gpt-test-1",
        "choices": [{"index": 0, "delta": {"content": "back"}, "finish_reason": "stop"}],
    },
]


def _client(handler) -> openai.OpenAI:
    return openai.OpenAI(
        api_key="test-key", http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )


def _network_client() -> openai.OpenAI:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("network hit during replay — replay must be offline")

    return _client(handler)


def test_record_then_offline_replay(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=COMPLETION_BODY)

    rec = AgentRewind(tmp_path)
    kwargs = dict(
        model="gpt-test-1", messages=[{"role": "user", "content": "what broke checkout?"}]
    )

    with rec.record("openai-run") as sess:
        live = _client(handler).chat.completions.create(**kwargs)
    assert live.choices[0].message.content == "roll back the deploy"

    run = rec.store.load(sess.run.run_id)
    assert run.steps[0].provider == "openai"
    assert run.steps[0].usage == {"input_tokens": 9, "output_tokens": 4}

    with rec.replay(sess.run.run_id) as replay_sess:
        replayed = _network_client().chat.completions.create(**kwargs)

    assert replayed.choices[0].message.content == "roll back the deploy"
    assert replay_sess.run.divergences == []


def test_streaming_record_and_replay(tmp_path):
    sse = "".join(f"data: {json.dumps(c)}\n\n" for c in CHUNKS) + "data: [DONE]\n\n"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=sse.encode(), headers={"content-type": "text/event-stream"}
        )

    rec = AgentRewind(tmp_path)
    kwargs = dict(
        model="gpt-test-1",
        messages=[{"role": "user", "content": "what broke checkout?"}],
        stream=True,
    )

    with rec.record("openai-stream") as sess:
        stream = _client(handler).chat.completions.create(**kwargs)
        text = "".join(c.choices[0].delta.content or "" for c in stream)
    assert text == "roll back"

    run = rec.store.load(sess.run.run_id)
    assert run.steps[0].streamed is True
    assert run.steps[0].chunks is not None and len(run.steps[0].chunks) == 2

    with rec.replay(sess.run.run_id) as replay_sess:
        stream = _network_client().chat.completions.create(**kwargs)
        replay_text = "".join(c.choices[0].delta.content or "" for c in stream)

    assert replay_text == "roll back"
    assert replay_sess.run.divergences == []
