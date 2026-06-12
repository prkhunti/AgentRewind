from __future__ import annotations

from agentrewind import AgentRewind, Replayed
from agentrewind.schema import StepKind


def test_capture_llm_records_and_replays(tmp_path):
    rec = AgentRewind(tmp_path)
    live_calls = []

    def fake_llm():
        live_calls.append(1)
        return {
            "model": "fake-1",
            "text": "the answer",
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }

    request = {"model": "fake-1", "messages": [{"role": "user", "content": "q"}]}

    with rec.record("manual") as sess:
        live = rec.capture_llm(provider="fake", request=request, call=fake_llm)
    assert live["text"] == "the answer"
    assert len(live_calls) == 1

    run = rec.store.load(sess.run.run_id)
    assert run.steps[0].kind is StepKind.LLM_CALL
    assert run.steps[0].provider == "fake"
    assert run.steps[0].usage == {"input_tokens": 10, "output_tokens": 5}

    with rec.replay(sess.run.run_id) as replay_sess:
        replayed = rec.capture_llm(provider="fake", request=request, call=fake_llm)

    assert len(live_calls) == 1  # not called again
    assert isinstance(replayed, Replayed)
    assert replayed.text == "the answer"
    assert replayed.get("usage").get("output_tokens") == 5
    assert replay_sess.run.divergences == []


def test_capture_llm_outside_session_calls_through(tmp_path):
    rec = AgentRewind(tmp_path)
    assert rec.capture_llm(provider="fake", request={"model": "m"}, call=lambda: {"ok": True}) == {
        "ok": True
    }


def test_replayed_wrapper_access():
    obj = Replayed.wrap({"a": {"b": [1, {"c": "deep"}]}, "text": "hi"})
    assert obj.text == "hi"
    assert obj.a.b[1].c == "deep"
    assert obj["a"]["b"][0] == 1
    assert obj.get("missing", "fallback") == "fallback"
    assert obj.model_dump()["text"] == "hi"
