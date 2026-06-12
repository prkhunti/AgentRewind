"""End-to-end: record the demo agent, replay it offline, catch mutations."""

from __future__ import annotations

import pytest
from agentrewind import AgentRewind, ReplayDivergenceError
from agentrewind.demo import record_demo, replay_demo
from agentrewind.diffing import DiffOp, diff_runs
from agentrewind.schema import RunStatus


def test_record_then_replay_is_clean_and_identical(tmp_path):
    recorded = record_demo(str(tmp_path))
    assert recorded.status is RunStatus.COMPLETED
    assert recorded.final_output and "payments-sdk" in recorded.final_output
    assert len(recorded.steps) == 5  # 3 llm calls + 2 tool calls

    replayed = replay_demo(str(tmp_path), run_ref=recorded.run_id)
    assert replayed.status is RunStatus.COMPLETED
    assert replayed.divergences == []
    assert replayed.final_output == recorded.final_output
    assert all(s.replayed for s in replayed.steps)


def test_variant_prompt_diverges_under_strict_replay(tmp_path):
    recorded = record_demo(str(tmp_path))
    with pytest.raises(ReplayDivergenceError):
        replay_demo(str(tmp_path), run_ref=recorded.run_id, variant=True)


def test_diff_pinpoints_the_prompt_change(tmp_path):
    rec = AgentRewind(str(tmp_path))
    a = record_demo(str(tmp_path))
    b = record_demo(str(tmp_path), variant=True)
    diff = diff_runs(rec.store.load(a.run_id), rec.store.load(b.run_id))
    assert diff.first_change_index == 0  # system prompt differs from the first llm call
    assert diff.entries[0].op is DiffOp.CHANGED
    assert "DETAILED" in diff.entries[0].request_diff


def test_replay_of_replay_source_chain(tmp_path):
    recorded = record_demo(str(tmp_path))
    replayed = replay_demo(str(tmp_path), run_ref=recorded.run_id)
    assert replayed.source_run_id == recorded.run_id
    assert replayed.mode.value == "replay"
