from __future__ import annotations

from agentrewind.fingerprint import fingerprint
from agentrewind.replay import ReplayCursor
from agentrewind.schema import DivergenceKind, Step, StepKind


def _step(index: int, content: str, kind: StepKind = StepKind.LLM_CALL, name: str = "m") -> Step:
    request = {"model": name, "messages": [{"role": "user", "content": content}]}
    return Step(
        index=index,
        kind=kind,
        name=name,
        provider="mock",
        fingerprint=fingerprint("mock", request),
        request=request,
        response={"text": f"response to {content}"},
    )


def _match(cursor: ReplayCursor, step: Step, position: int = 0):
    return cursor.match(
        kind=step.kind, name=step.name, fp=step.fingerprint, request=step.request, position=position
    )


def test_exact_in_order_match():
    steps = [_step(0, "one"), _step(1, "two")]
    cursor = ReplayCursor(steps)
    matched, div = _match(cursor, steps[0])
    assert matched is steps[0] and div is None
    matched, div = _match(cursor, steps[1], position=1)
    assert matched is steps[1] and div is None
    assert cursor.unplayed() == []


def test_out_of_order_exact_match_flags_divergence():
    steps = [_step(0, "one"), _step(1, "two")]
    cursor = ReplayCursor(steps)
    matched, div = _match(cursor, steps[1])
    assert matched is steps[1]
    assert div is not None and div.kind is DivergenceKind.MISMATCH
    assert "out of order" in div.detail


def test_fuzzy_match_above_threshold():
    recorded = _step(0, "summarize the overnight checkout alerts for me")
    probe = _step(0, "summarize the overnight checkout alerts for us")
    cursor = ReplayCursor([recorded])
    matched, div = _match(cursor, probe)
    assert matched is recorded
    assert div is not None and div.kind is DivergenceKind.MISMATCH
    assert div.similarity is not None and div.similarity >= 0.85
    assert "recorded" in div.detail and "replayed" in div.detail  # unified diff present


def test_unmatched_below_threshold():
    recorded = _step(0, "summarize alerts")
    probe = _step(0, "write a haiku about databases entirely unrelated to anything recorded here")
    cursor = ReplayCursor([recorded])
    matched, div = _match(cursor, probe)
    assert matched is None
    assert div is not None and div.kind is DivergenceKind.UNMATCHED


def test_kind_mismatch_never_matches():
    recorded = _step(0, "one", kind=StepKind.TOOL_CALL, name="search")
    probe = _step(0, "one", kind=StepKind.LLM_CALL, name="search")
    cursor = ReplayCursor([recorded])
    matched, div = _match(cursor, probe)
    assert matched is None and div is not None


def test_unplayed_reports_remaining_steps():
    steps = [_step(0, "one"), _step(1, "two"), _step(2, "three")]
    cursor = ReplayCursor(steps)
    _match(cursor, steps[0])
    unplayed = cursor.unplayed()
    assert [d.step_index for d in unplayed] == [1, 2]
    assert all(d.kind is DivergenceKind.UNPLAYED for d in unplayed)
