"""Cassette store — one JSON file per run, git-committable by design.

Runs are stored as plain JSON under `<home>/runs/<run_id>.json` so a recorded
failure can be committed next to the test that replays it. See
docs/adrs/adr-001-file-based-cassette-store.md for why this isn't a database.
"""

from __future__ import annotations

import os
import re
import secrets
import tempfile
import time
from pathlib import Path

from pydantic import ValidationError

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
    read_only : bool
        Do not create directories and reject mutations (for the viewer).
    """

    def __init__(self, home: str | Path | None = None, *, read_only: bool = False) -> None:
        root = Path(home or os.environ.get("AGENTREWIND_HOME") or DEFAULT_HOME)
        self.home = root
        self.runs_dir = root / "runs"
        self.read_only = read_only
        if not read_only:
            self.runs_dir.mkdir(parents=True, exist_ok=True)

    # ── Write ─────────────────────────────────────────────────────────────────

    def save(self, run: Run) -> Path:
        """Atomically write a run's cassette file and return its path."""
        if self.read_only:
            raise PermissionError("cassette store is read-only")
        path = self._safe_path(run.run_id)
        fd, temporary = tempfile.mkstemp(dir=self.runs_dir, suffix=".tmp")
        tmp = Path(temporary)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as output:
                output.write(run.model_dump_json(indent=2) + "\n")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
        return path

    def delete(self, ref: str) -> str:
        """Delete the cassette matching `ref`; returns the deleted run id."""
        if self.read_only:
            raise PermissionError("cassette store is read-only")
        run_id = self._resolve(ref)
        self._safe_path(run_id).unlink()
        return run_id

    # ── Read ──────────────────────────────────────────────────────────────────

    def load(self, ref: str) -> Run:
        """Load a run by exact id, unique prefix, or the literal ref "latest"."""
        run_id = self._resolve(ref)
        return self._read(run_id)

    def list(self) -> list[Run]:
        """All runs, newest first."""
        runs = []
        for path in sorted(self.runs_dir.glob("*.json")):
            try:
                runs.append(self._read(path.stem))
            except RunNotFoundError:
                continue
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
        return self._safe_path(self._resolve(ref))

    # ── Internals ─────────────────────────────────────────────────────────────

    def _safe_path(self, run_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
            raise RunNotFoundError("run references must contain only letters, digits, _ or -")
        path = self.runs_dir / f"{run_id}.json"
        if path.is_symlink() or path.resolve().parent != self.runs_dir.resolve():
            raise RunNotFoundError("cassette path must remain inside the store")
        return path

    def _read(self, run_id: str) -> Run:
        path = self._safe_path(run_id)
        # Do not follow a symlink swapped in after resolution on supported platforms.
        try:
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        except OSError as exc:
            raise RunNotFoundError(f"cannot read cassette {run_id!r}") from exc
        try:
            with os.fdopen(fd, encoding="utf-8") as source:
                run = Run.model_validate_json(source.read())
        except (ValidationError, UnicodeError) as exc:
            raise RunNotFoundError(f"Invalid cassette data for {run_id!r}") from exc
        if run.run_id != run_id:
            raise RunNotFoundError("cassette ID does not match its filename")
        return run

    def _resolve(self, ref: str) -> str:
        if ref == "latest":
            return self.latest().run_id
        path = self._safe_path(ref)
        if path.is_file():
            return ref
        candidates = []
        for p in self.runs_dir.glob("*.json"):
            try:
                self._safe_path(p.stem)
            except RunNotFoundError:
                continue
            candidates.append(p.stem)
        matches = [name for name in candidates if name.startswith(ref)]
        if not matches:
            matches = [name for name in candidates if ref in name]
        if not matches:
            raise RunNotFoundError(f"no run matches {ref!r}")
        if len(matches) > 1:
            raise AmbiguousRunError(f"{ref!r} matches multiple runs: {', '.join(sorted(matches))}")
        return matches[0]
