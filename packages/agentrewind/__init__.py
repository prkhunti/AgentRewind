"""AgentRewind — record, rewind, and replay AI agent runs.

Time-travel debugging and zero-cost regression tests for LLM agents.
"""

from __future__ import annotations

from .recorder import AgentRewind, Replayed, Session, current_session
from .replay import ReplayDivergenceError
from .schema import Divergence, ReplayPolicy, Run, RunMode, RunStatus, Step, StepKind
from .store import FileStore, RunNotFoundError

__version__ = "0.1.0"

__all__ = [
    "AgentRewind",
    "Divergence",
    "FileStore",
    "Replayed",
    "ReplayDivergenceError",
    "ReplayPolicy",
    "Run",
    "RunMode",
    "RunNotFoundError",
    "RunStatus",
    "Session",
    "Step",
    "StepKind",
    "current_session",
    "__version__",
]
