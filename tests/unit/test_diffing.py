from __future__ import annotations

from agentrewind import AgentRewind
from agentrewind.diffing import DiffOp, diff_runs, render_diff


def _record(rec: AgentRewind, name: str, queries: list[str]):
    @rec.tool
    def search(query: str) -> str:
        return f"hits for {query}"

    with rec.record(name) as sess:
        for q in queries:
            search(q)
    return rec.store.load(sess.run.run_id)


def test_identical_runs_have_no_changes(tmp_path):
    rec = AgentRewind(tmp_path)
    a = _record(rec, "a", ["one", "two"])
    b = _record(rec, "b", ["one", "two"])
    diff = diff_runs(a, b)
    assert diff.first_change_index is None
    assert all(e.op is DiffOp.EQUAL for e in diff.entries)
    assert "identical" in render_diff(diff)


def test_changed_step_detected_at_right_position(tmp_path):
    rec = AgentRewind(tmp_path)
    a = _record(rec, "a", ["one", "two", "three"])
    b = _record(rec, "b", ["one", "TWO-CHANGED", "three"])
    diff = diff_runs(a, b)
    assert diff.first_change_index == 1
    assert diff.entries[1].op is DiffOp.CHANGED
    assert diff.entries[0].op is DiffOp.EQUAL
    assert diff.entries[2].op is DiffOp.EQUAL
    assert "TWO-CHANGED" in diff.entries[1].request_diff


def test_added_and_removed_steps(tmp_path):
    rec = AgentRewind(tmp_path)
    a = _record(rec, "a", ["one", "two"])
    b = _record(rec, "b", ["one", "two", "extra"])
    diff = diff_runs(a, b)
    assert [e.op for e in diff.entries] == [DiffOp.EQUAL, DiffOp.EQUAL, DiffOp.ADDED]

    diff_rev = diff_runs(b, a)
    assert DiffOp.REMOVED in [e.op for e in diff_rev.entries]
