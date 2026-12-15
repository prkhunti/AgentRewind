"""Anthropic SDK instrumentation, exercised against an httpx mock transport."""

from __future__ import annotations

import pytest

anthropic = pytest.importorskip("anthropic")
httpx = pytest.importorskip("httpx2")

from agentrewind import AgentRewind  # noqa: E402

MESSAGE_BODY = {
    "id": "msg_01",
    "type": "message",
    "role": "assistant",
    "model": "claude-test-1",
    "content": [{"type": "text", "text": "rollback payments-sdk"}],
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "usage": {"input_tokens": 12, "output_tokens": 4},
}


def _client(handler) -> anthropic.Anthropic:
    return anthropic.Anthropic(
        api_key="test-key", http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )


def _network_client() -> anthropic.Anthropic:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("network hit during replay — replay must be offline")

    return _client(handler)


def test_record_then_offline_replay(tmp_path):
    hits = []

    def handler(request: httpx.Request) -> httpx.Response:
        hits.append(request.url.path)
        return httpx.Response(200, json=MESSAGE_BODY)

    rec = AgentRewind(tmp_path)
    kwargs = dict(
        model="claude-test-1",
        max_tokens=64,
        messages=[{"role": "user", "content": "what broke checkout?"}],
    )

    with rec.record("anthropic-run") as sess:
        live = _client(handler).messages.create(**kwargs)
    assert hits == ["/v1/messages"]
    assert live.content[0].text == "rollback payments-sdk"

    run = rec.store.load(sess.run.run_id)
    assert run.steps[0].provider == "anthropic"
    assert run.steps[0].usage == {"input_tokens": 12, "output_tokens": 4}

    # Replay: client whose transport raises on any network use.
    with rec.replay(sess.run.run_id) as replay_sess:
        replayed = _network_client().messages.create(**kwargs)

    assert replayed.content[0].text == "rollback payments-sdk"
    assert isinstance(replayed, anthropic.types.Message)
    assert replay_sess.run.divergences == []


def test_changed_prompt_is_caught(tmp_path):
    rec = AgentRewind(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=MESSAGE_BODY)

    with rec.record("anthropic-run") as sess:
        _client(handler).messages.create(
            model="claude-test-1",
            max_tokens=64,
            messages=[{"role": "user", "content": "what broke checkout?"}],
        )

    from agentrewind import ReplayDivergenceError

    with pytest.raises(ReplayDivergenceError):
        with rec.replay(sess.run.run_id):
            _network_client().messages.create(
                model="claude-test-1",
                max_tokens=64,
                messages=[{"role": "user", "content": "write me a sonnet about croissants"}],
            )


def test_unpatched_behavior_outside_session(tmp_path):
    # Ensure patches are installed, then verify pass-through without a session.
    AgentRewind(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=MESSAGE_BODY)

    live = _client(handler).messages.create(
        model="claude-test-1", max_tokens=64, messages=[{"role": "user", "content": "hi"}]
    )
    assert live.content[0].text == "rollback payments-sdk"
