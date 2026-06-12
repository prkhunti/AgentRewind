from __future__ import annotations

import pytest
from agentrewind import AgentRewind, ReplayDivergenceError
from agentrewind.schema import ReplayPolicy, RunStatus, StepKind


def test_tool_records_steps(tmp_path):
    rec = AgentRewind(tmp_path)
    calls = []

    @rec.tool
    def search(query: str) -> list[str]:
        calls.append(query)
        return [f"result for {query}"]

    with rec.record("toolrun") as sess:
        assert search("alpha") == ["result for alpha"]
        assert search("beta") == ["result for beta"]

    assert calls == ["alpha", "beta"]
    run = rec.store.load(sess.run.run_id)
    assert run.status is RunStatus.COMPLETED
    assert [s.kind for s in run.steps] == [StepKind.TOOL_CALL, StepKind.TOOL_CALL]
    assert run.steps[0].response == ["result for alpha"]


def test_tool_replay_does_not_execute_function(tmp_path):
    rec = AgentRewind(tmp_path)
    calls = []

    @rec.tool
    def search(query: str) -> list[str]:
        calls.append(query)
        return [f"result for {query}"]

    with rec.record("toolrun") as sess:
        search("alpha")
    recorded_id = sess.run.run_id
    calls.clear()

    with rec.replay(recorded_id) as replay_sess:
        result = search("alpha")

    assert calls == []  # side effect NOT repeated
    assert result == ["result for alpha"]
    assert replay_sess.run.divergences == []
    assert replay_sess.run.steps[0].replayed is True


def test_tool_replay_strict_raises_on_changed_args(tmp_path):
    rec = AgentRewind(tmp_path)

    @rec.tool
    def lookup(key: str) -> str:
        return key.upper()

    with rec.record("toolrun") as sess:
        lookup("expected-key-value-one")

    with pytest.raises(ReplayDivergenceError):
        with rec.replay(sess.run.run_id, policy=ReplayPolicy.STRICT):
            lookup("a completely different key that shares nothing")


def test_tool_replay_lenient_serves_fuzzy_match(tmp_path):
    rec = AgentRewind(tmp_path)

    @rec.tool
    def lookup(key: str) -> str:
        return key.upper()

    with rec.record("toolrun") as sess:
        lookup("checkout-service-latency-alerts")

    with rec.replay(sess.run.run_id, policy="lenient") as replay_sess:
        result = lookup("checkout-service-latency-alert")

    assert result == "CHECKOUT-SERVICE-LATENCY-ALERTS"  # served from cassette
    assert len(replay_sess.run.divergences) == 1


def test_tool_outside_session_passes_through(tmp_path):
    rec = AgentRewind(tmp_path)

    @rec.tool
    def double(x: int) -> int:
        return x * 2

    assert double(21) == 42
    assert rec.store.list() == []


def test_strict_replay_fails_on_unplayed_steps(tmp_path):
    rec = AgentRewind(tmp_path)

    @rec.tool
    def step_tool(n: int) -> int:
        return n

    with rec.record("toolrun") as sess:
        step_tool(1)
        step_tool(2)

    with pytest.raises(ReplayDivergenceError, match="unplayed"):
        with rec.replay(sess.run.run_id):
            step_tool(1)  # stops early — recorded step 2 never replayed


def test_failed_run_persists_error(tmp_path):
    rec = AgentRewind(tmp_path)
    with pytest.raises(ValueError):
        with rec.record("boom") as sess:
            raise ValueError("kaput")
    run = rec.store.load(sess.run.run_id)
    assert run.status is RunStatus.FAILED
    assert "kaput" in (run.error or "")
