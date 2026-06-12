"""Cassette store — one JSON file per run, git-committable by design.

Runs are stored as plain JSON under `<home>/runs/<run_id>.json` so a recorded
failure can be committed next to the test that replays it. See
docs/adrs/adr-001-file-based-cassette-store.md for why this isn't a database.
"""

from __future__ import annotations

import os
import secrets
import time
from pathlib import Path

from .schema import Run, RunMode

DEFAULT_HOME = ".agentrewind"


class RunNotFoundError(LookupError):
    """No cassette matches the given reference."""


class AmbiguousRunError(LookupError):
    """A run prefix matched more than one cassette."""


def new_run_id() -> str:
    """Time-sortable run id: 20260612-153001-a1b2c3."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{secrets.token_hex(3)}"


class FileStore:
    """Filesystem-backed cassette store.

    Parameters
    ----------
    home : str | Path | None
        Root directory for cassettes. Defaults to `$AGENTREWIND_HOME`, then
        `./.agentrewind`.
    """

    def __init__(self, home: str | Path | None = None) -> None:
        root = Path(home or os.environ.get("AGENTREWIND_HOME") or DEFAULT_HOME)
        self.home = root
        self.runs_dir = root / "runs"
        self.runs_dir.mkdir(parents=True, exist_ok=True)

    # ── Write ─────────────────────────────────────────────────────────────────

    def save(self, run: Run) -> Path:
        """Atomically write a run's cassette file and return its path."""
        path = self.runs_dir / f"{run.run_id}.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(run.model_dump_json(indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
        return path

    def delete(self, ref: str) -> str:
        """Delete the cassette matching `ref`; returns the deleted run id."""
        run_id = self._resolve(ref)
        (self.runs_dir / f"{run_id}.json").unlink()
        return run_id

    # ── Read ──────────────────────────────────────────────────────────────────

    def load(self, ref: str) -> Run:
        """Load a run by exact id, unique prefix, or the literal ref "latest"."""
        run_id = self._resolve(ref)
        raw = (self.runs_dir / f"{run_id}.json").read_text(encoding="utf-8")
        return Run.model_validate_json(raw)

    def list(self) -> list[Run]:
        """All runs, newest first."""
        runs = [
            Run.model_validate_json(p.read_text(encoding="utf-8"))
            for p in sorted(self.runs_dir.glob("*.json"))
        ]
        return sorted(runs, key=lambda r: r.created_at, reverse=True)

    def latest(self, mode: RunMode | None = None, source_run_id: str | None = None) -> Run:
        """Most recent run, optionally filtered by mode and/or source run."""
        for run in self.list():
            if mode is not None and run.mode is not mode:
                continue
            if source_run_id is not None and run.source_run_id != source_run_id:
                continue
            return run
        raise RunNotFoundError("no matching runs recorded yet")

    def path_for(self, ref: str) -> Path:
        """Filesystem path of the cassette matching `ref`."""
        return self.runs_dir / f"{self._resolve(ref)}.json"

    # ── Internals ─────────────────────────────────────────────────────────────

    def _resolve(self, ref: str) -> str:
        if ref == "latest":
            return self.latest().run_id
        if (self.runs_dir / f"{ref}.json").exists():
            return ref
        matches = [p.stem for p in self.runs_dir.glob(f"{ref}*.json")]
        if not matches:
            # Also allow matching on the random suffix people tend to copy.
            matches = [p.stem for p in self.runs_dir.glob(f"*{ref}*.json")]
        if not matches:
            raise RunNotFoundError(f"no run matches {ref!r}")
        if len(matches) > 1:
            raise AmbiguousRunError(f"{ref!r} matches multiple runs: {', '.join(sorted(matches))}")
        return matches[0]
