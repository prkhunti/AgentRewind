"""Trace schema — the cassette format every other module reads and writes."""

from __future__ import annotations

import enum
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

SCHEMA_VERSION = 2


def utcnow() -> datetime:
    """Timezone-aware UTC now (cassettes always store UTC)."""
    return datetime.now(UTC)


# ── Enums ─────────────────────────────────────────────────────────────────────


class StepKind(enum.StrEnum):
    LLM_CALL = "llm_call"
    TOOL_CALL = "tool_call"


class RunMode(enum.StrEnum):
    RECORD = "record"
    REPLAY = "replay"


class RunStatus(enum.StrEnum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class ReplayPolicy(enum.StrEnum):
    STRICT = "strict"  # any divergence raises immediately
    LENIENT = "lenient"  # request drift is logged and served; structural breaks still raise


class DivergenceKind(enum.StrEnum):
    MISMATCH = "mismatch"  # request differs from the recording at this position
    UNMATCHED = "unmatched"  # no recorded step could be matched at all
    UNPLAYED = "unplayed"  # recorded step was never reached during replay


# ── Models ────────────────────────────────────────────────────────────────────


class Step(BaseModel):
    """One intercepted call — an LLM request/response pair or a tool invocation."""

    index: int
    kind: StepKind
    name: str  # model name for LLM calls, function name for tool calls
    provider: str  # "anthropic" | "openai" | "tool" | custom (manual capture)
    fingerprint: str
    request: dict[str, Any]
    response: Any = None
    error: str | None = None
    started_at: datetime = Field(default_factory=utcnow)
    latency_ms: float = 0.0
    usage: dict[str, int] = Field(default_factory=dict)  # input_tokens / output_tokens
    streamed: bool = False
    chunks: list[Any] | None = None  # raw stream chunks when streamed
    replayed: bool = False  # True when served from a cassette instead of executed


class Divergence(BaseModel):
    """A point where a replay deviated from its source recording."""

    step_index: int
    kind: DivergenceKind
    expected_fingerprint: str | None = None
    actual_fingerprint: str | None = None
    similarity: float | None = None
    detail: str = ""


class Run(BaseModel):
    """A complete recorded or replayed agent run — one cassette file."""

    schema_version: int = SCHEMA_VERSION
    run_id: str
    name: str
    mode: RunMode = RunMode.RECORD
    status: RunStatus = RunStatus.IN_PROGRESS
    source_run_id: str | None = None  # set on replays: the cassette replayed against
    created_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime | None = None
    steps: list[Step] = Field(default_factory=list)
    divergences: list[Divergence] = Field(default_factory=list)
    final_output: Any = None  # set via Session.set_output(); used by exported tests
    error: str | None = None
    meta: dict[str, str] = Field(default_factory=dict)


def run_summary(run: Run) -> dict[str, Any]:
    """Flat summary used by the CLI table and the viewer's run list."""
    llm_steps = [s for s in run.steps if s.kind is StepKind.LLM_CALL]
    tool_steps = [s for s in run.steps if s.kind is StepKind.TOOL_CALL]
    duration_ms: float | None = None
    if run.finished_at is not None:
        duration_ms = (run.finished_at - run.created_at).total_seconds() * 1000
    return {
        "run_id": run.run_id,
        "name": run.name,
        "mode": run.mode.value,
        "status": run.status.value,
        "source_run_id": run.source_run_id,
        "created_at": run.created_at.isoformat(),
        "duration_ms": duration_ms,
        "steps": len(run.steps),
        "llm_calls": len(llm_steps),
        "tool_calls": len(tool_steps),
        "input_tokens": sum(s.usage.get("input_tokens", 0) for s in run.steps),
        "output_tokens": sum(s.usage.get("output_tokens", 0) for s in run.steps),
        "divergences": len(run.divergences),
        "error": run.error,
    }
