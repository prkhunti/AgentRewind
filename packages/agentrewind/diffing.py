"""Run diffing — align two trajectories and pinpoint where they diverge."""

from __future__ import annotations

import difflib
import enum

from pydantic import BaseModel

from .fingerprint import request_diff, similarity
from .schema import Run, Step, run_summary


class DiffOp(enum.StrEnum):
    EQUAL = "equal"
    CHANGED = "changed"
    ADDED = "added"  # present only in run B
    REMOVED = "removed"  # present only in run A


class StepDiff(BaseModel):
    op: DiffOp
    a_index: int | None = None
    b_index: int | None = None
    kind: str
    name: str
    similarity: float | None = None
    request_diff: str = ""
    latency_delta_ms: float | None = None
    output_tokens_delta: int | None = None


class RunDiff(BaseModel):
    run_a: str
    run_b: str
    entries: list[StepDiff]
    first_change_index: int | None = None
    summary_a: dict
    summary_b: dict


def diff_runs(a: Run, b: Run) -> RunDiff:
    """Align two runs step-by-step and classify each position.

    Parameters
    ----------
    a, b : Run
        The runs to compare (a is the baseline).

    Returns
    -------
    RunDiff
        Aligned entries plus per-run summaries; `first_change_index` is the
        entry index of the first non-equal step.
    """
    matcher = difflib.SequenceMatcher(
        None, [s.fingerprint for s in a.steps], [s.fingerprint for s in b.steps]
    )
    entries: list[StepDiff] = []
    for tag, a_lo, a_hi, b_lo, b_hi in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(a_hi - a_lo):
                entries.append(_pair(a.steps[a_lo + offset], b.steps[b_lo + offset], DiffOp.EQUAL))
        elif tag == "replace":
            a_block, b_block = a.steps[a_lo:a_hi], b.steps[b_lo:b_hi]
            for sa, sb in zip(a_block, b_block):
                entries.append(_pair(sa, sb, DiffOp.CHANGED))
            for sa in a_block[len(b_block) :]:
                entries.append(_solo(sa, DiffOp.REMOVED, side="a"))
            for sb in b_block[len(a_block) :]:
                entries.append(_solo(sb, DiffOp.ADDED, side="b"))
        elif tag == "delete":
            for sa in a.steps[a_lo:a_hi]:
                entries.append(_solo(sa, DiffOp.REMOVED, side="a"))
        elif tag == "insert":
            for sb in b.steps[b_lo:b_hi]:
                entries.append(_solo(sb, DiffOp.ADDED, side="b"))

    first_change = next((i for i, e in enumerate(entries) if e.op is not DiffOp.EQUAL), None)
    return RunDiff(
        run_a=a.run_id,
        run_b=b.run_id,
        entries=entries,
        first_change_index=first_change,
        summary_a=run_summary(a),
        summary_b=run_summary(b),
    )


def _pair(sa: Step, sb: Step, op: DiffOp) -> StepDiff:
    return StepDiff(
        op=op,
        a_index=sa.index,
        b_index=sb.index,
        kind=sb.kind.value,
        name=sb.name if sa.name == sb.name else f"{sa.name} → {sb.name}",
        similarity=round(similarity(sa.request, sb.request), 4) if op is DiffOp.CHANGED else None,
        request_diff=request_diff(sa.request, sb.request) if op is DiffOp.CHANGED else "",
        latency_delta_ms=round(sb.latency_ms - sa.latency_ms, 2),
        output_tokens_delta=(sb.usage.get("output_tokens", 0) - sa.usage.get("output_tokens", 0)),
    )


def _solo(step: Step, op: DiffOp, side: str) -> StepDiff:
    return StepDiff(
        op=op,
        a_index=step.index if side == "a" else None,
        b_index=step.index if side == "b" else None,
        kind=step.kind.value,
        name=step.name,
    )


_MARKERS = {DiffOp.EQUAL: " =", DiffOp.CHANGED: " ~", DiffOp.ADDED: " +", DiffOp.REMOVED: " -"}


def render_diff(diff: RunDiff) -> str:
    """Terminal rendering of a RunDiff."""
    out: list[str] = []
    sa, sb = diff.summary_a, diff.summary_b
    out.append(f"diff {diff.run_a} ({sa['name']}) → {diff.run_b} ({sb['name']})")
    out.append(
        f"  steps {sa['steps']} → {sb['steps']}   "
        f"output tokens {sa['output_tokens']} → {sb['output_tokens']}"
    )
    out.append("")
    for entry in diff.entries:
        pos = f"{_fmt_idx(entry.a_index)}|{_fmt_idx(entry.b_index)}"
        line = f"{_MARKERS[entry.op]} [{pos}] {entry.kind:<9} {entry.name}"
        if entry.similarity is not None:
            line += f"  (similarity {entry.similarity:.2f})"
        out.append(line)
    if diff.first_change_index is not None:
        first = diff.entries[diff.first_change_index]
        out.append("")
        out.append(f"first change at entry {diff.first_change_index} ({first.op.value}):")
        if first.request_diff:
            out.append(first.request_diff)
    else:
        out.append("runs are identical (by request fingerprints)")
    return "\n".join(out)


def _fmt_idx(idx: int | None) -> str:
    return f"{idx:>3}" if idx is not None else "  ·"
