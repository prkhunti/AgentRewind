"""Replay determinism: ten replays of the same cassette must be byte-identical."""

from __future__ import annotations

from agentrewind.demo import record_demo, replay_demo


def test_ten_replays_are_identical(tmp_path):
    recorded = record_demo(str(tmp_path))
    outputs = set()
    fingerprints = set()
    for _ in range(10):
        replayed = replay_demo(str(tmp_path), run_ref=recorded.run_id)
        assert replayed.divergences == []
        outputs.add(str(replayed.final_output))
        fingerprints.add(tuple(s.fingerprint for s in replayed.steps))
    assert len(outputs) == 1
    assert len(fingerprints) == 1
    assert outputs == {str(recorded.final_output)}
