"""Replay match cascade — decides which recorded step answers an intercepted call.

Cascade order (see docs/adrs/adr-002-fingerprint-and-match-cascade.md):

1. exact fingerprint at the current position        → clean match
2. exact fingerprint at any unconsumed position     → match + order divergence
3. same kind & name at current position, request
   similarity >= threshold                          → match + mismatch divergence
4. nothing                                          → unmatched divergence

Strict policy raises on any divergence; lenient serves through 2 and 3 and only
raises when no response can be produced at all (4).
"""

from __future__ import annotations

import os

from .fingerprint import request_diff, similarity
from .schema import Divergence, DivergenceKind, Step, StepKind

DEFAULT_FUZZY_THRESHOLD = 0.85


class ReplayDivergenceError(RuntimeError):
    """A replay deviated from its source recording."""

    def __init__(self, divergence: Divergence, message: str) -> None:
        super().__init__(message)
        self.divergence = divergence


class ReplayCursor:
    """Walks a recorded run's steps, matching intercepted calls against them."""

    def __init__(self, steps: list[Step], fuzzy_threshold: float | None = None) -> None:
        self._steps = steps
        self._consumed: set[int] = set()
        if fuzzy_threshold is None:
            fuzzy_threshold = float(
                os.environ.get("AGENTREWIND_FUZZY_THRESHOLD", DEFAULT_FUZZY_THRESHOLD)
            )
        self.fuzzy_threshold = fuzzy_threshold

    # ── Matching ──────────────────────────────────────────────────────────────

    def match(
        self,
        *,
        kind: StepKind,
        name: str,
        fp: str,
        request: dict,
        position: int,
    ) -> tuple[Step | None, Divergence | None]:
        """Match one intercepted call against the recording.

        Parameters
        ----------
        kind : StepKind
            llm_call or tool_call.
        name : str
            Model name or tool name of the intercepted call.
        fp : str
            Fingerprint of the intercepted request.
        request : dict
            The intercepted request (used for fuzzy similarity and diffs).
        position : int
            Step index in the *replaying* run, used in divergence reports.

        Returns
        -------
        tuple[Step | None, Divergence | None]
            The recorded step to serve (or None), and a divergence if the
            match was anything other than exact-in-order.
        """
        expected = self._next_unconsumed()

        # 1. Exact match at the current position.
        if (
            expected is not None
            and expected.fingerprint == fp
            and expected.kind is kind
            and expected.name == name
        ):
            self._consumed.add(expected.index)
            return expected, None

        # 2. Exact match anywhere ahead — same call, different order.
        for step in self._unconsumed():
            if step.fingerprint == fp and step.kind is kind and step.name == name:
                self._consumed.add(step.index)
                return step, Divergence(
                    step_index=position,
                    kind=DivergenceKind.MISMATCH,
                    expected_fingerprint=expected.fingerprint if expected else None,
                    actual_fingerprint=fp,
                    similarity=1.0,
                    detail=(
                        f"call matched recorded step {step.index} out of order "
                        f"(expected step {expected.index if expected else '<none>'} next)"
                    ),
                )

        # 3. Fuzzy match at the current position.
        if expected is not None and expected.kind is kind and expected.name == name:
            score = similarity(expected.request, request)
            if score >= self.fuzzy_threshold:
                self._consumed.add(expected.index)
                return expected, Divergence(
                    step_index=position,
                    kind=DivergenceKind.MISMATCH,
                    expected_fingerprint=expected.fingerprint,
                    actual_fingerprint=fp,
                    similarity=round(score, 4),
                    detail=request_diff(expected.request, request),
                )

        # 4. Nothing usable.
        expected_desc = (
            f"{expected.kind.value} {expected.name!r} (step {expected.index})"
            if expected is not None
            else "<end of recording>"
        )
        return None, Divergence(
            step_index=position,
            kind=DivergenceKind.UNMATCHED,
            expected_fingerprint=expected.fingerprint if expected else None,
            actual_fingerprint=fp,
            similarity=(
                round(similarity(expected.request, request), 4) if expected is not None else None
            ),
            detail=(
                f"no recorded step matches this {kind.value} to {name!r}; "
                f"next recorded step was {expected_desc}"
                + ("\n" + request_diff(expected.request, request) if expected is not None else "")
            ),
        )

    def unplayed(self) -> list[Divergence]:
        """Divergences for recorded steps the replay never reached."""
        return [
            Divergence(
                step_index=step.index,
                kind=DivergenceKind.UNPLAYED,
                expected_fingerprint=step.fingerprint,
                detail=f"recorded {step.kind.value} {step.name!r} was never replayed",
            )
            for step in self._unconsumed()
        ]

    # ── Internals ─────────────────────────────────────────────────────────────

    def _unconsumed(self) -> list[Step]:
        return [s for s in self._steps if s.index not in self._consumed]

    def _next_unconsumed(self) -> Step | None:
        remaining = self._unconsumed()
        return remaining[0] if remaining else None


def describe(divergence: Divergence) -> str:
    """One-paragraph human-readable rendering of a divergence."""
    head = f"[{divergence.kind.value}] at replay step {divergence.step_index}"
    if divergence.similarity is not None:
        head += f" (similarity {divergence.similarity:.2f})"
    return f"{head}\n{divergence.detail}" if divergence.detail else head
