"""Recorder — sessions that capture (or replay) every LLM and tool call.

Usage::

    from agentrewind import AgentRewind

    rec = AgentRewind()

    @rec.tool
    def search(query: str) -> list[str]: ...

    with rec.session("research-agent"):
        ...  # anthropic / openai calls are auto-recorded

    with rec.replay("latest"):
        ...  # same code, served from the cassette, offline
"""

from __future__ import annotations

import functools
import json
import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from . import fingerprint as fp_mod
from .replay import ReplayCursor, ReplayDivergenceError, describe
from .schema import (
    SCHEMA_VERSION,
    Divergence,
    ReplayPolicy,
    Run,
    RunMode,
    RunStatus,
    Step,
    StepKind,
    utcnow,
)
from .store import FileStore, new_run_id

_current: ContextVar[Session | None] = ContextVar("agentrewind_session", default=None)


def current_session() -> Session | None:
    """The active recording/replaying session in this context, if any."""
    return _current.get()


# ── JSON-safe serialization helpers ───────────────────────────────────────────


def _default(obj: Any) -> Any:
    for attr in ("model_dump", "dict"):
        method = getattr(obj, attr, None)
        if callable(method):
            try:
                return method()
            except Exception:  # noqa: BLE001 - any dump failure falls through to str
                pass
    return str(obj)


def json_safe(obj: Any) -> Any:
    """Round-trip an object through JSON so it can live in a cassette."""
    return json.loads(json.dumps(obj, default=_default))


def dump_response(result: Any) -> Any:
    """Serialize an SDK response object (pydantic-based or plain) to JSON data."""
    method = getattr(result, "model_dump", None)
    if callable(method):
        try:
            return json_safe(method(mode="json"))
        except TypeError:
            return json_safe(method())
    return json_safe(result)


def extract_usage(data: Any) -> dict[str, int]:
    """Best-effort token usage from a serialized LLM response."""
    if not isinstance(data, dict):
        return {}
    usage = data.get("usage")
    if not isinstance(usage, dict):
        return {}
    out: dict[str, int] = {}
    for key in ("input_tokens", "prompt_tokens"):
        if isinstance(usage.get(key), int):
            out["input_tokens"] = usage[key]
            break
    for key in ("output_tokens", "completion_tokens"):
        if isinstance(usage.get(key), int):
            out["output_tokens"] = usage[key]
            break
    return out


class Replayed:
    """Attribute + key access over recorded JSON, mimicking SDK response objects."""

    __slots__ = ("_data",)

    def __init__(self, data: dict[str, Any]) -> None:
        object.__setattr__(self, "_data", data)

    @classmethod
    def wrap(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return cls(data)
        if isinstance(data, list):
            return [cls.wrap(item) for item in data]
        return data

    def __getattr__(self, item: str) -> Any:
        data = object.__getattribute__(self, "_data")
        if item in data:
            return Replayed.wrap(data[item])
        raise AttributeError(item)

    def __getitem__(self, item: str) -> Any:
        return Replayed.wrap(object.__getattribute__(self, "_data")[item])

    def get(self, item: str, default: Any = None) -> Any:
        data = object.__getattribute__(self, "_data")
        return Replayed.wrap(data.get(item, default))

    def model_dump(self) -> dict[str, Any]:
        return object.__getattribute__(self, "_data")

    def __eq__(self, other: object) -> bool:
        data = object.__getattribute__(self, "_data")
        if isinstance(other, Replayed):
            return data == object.__getattribute__(other, "_data")
        return data == other

    def __repr__(self) -> str:
        return f"Replayed({object.__getattribute__(self, '_data')!r})"


# ── Stream wrappers ───────────────────────────────────────────────────────────


class RecordingStream:
    """Wraps a provider stream: yields chunks through while accumulating them."""

    def __init__(self, inner: Any, on_complete: Callable[[list[Any]], None]) -> None:
        self._inner = inner
        self._on_complete = on_complete
        self._chunks: list[Any] = []
        self._finalized = False

    def __iter__(self) -> Iterator[Any]:
        for chunk in self._inner:
            self._chunks.append(chunk)
            yield chunk
        self._finalize()

    def _finalize(self) -> None:
        if not self._finalized:
            self._finalized = True
            self._on_complete(self._chunks)

    def __enter__(self) -> RecordingStream:
        enter = getattr(self._inner, "__enter__", None)
        if callable(enter):
            enter()
        return self

    def __exit__(self, *exc: Any) -> None:
        exit_ = getattr(self._inner, "__exit__", None)
        if callable(exit_):
            exit_(*exc)
        self._finalize()

    def close(self) -> None:
        close = getattr(self._inner, "close", None)
        if callable(close):
            close()
        self._finalize()


class ReplayStream:
    """Iterates recorded chunks as attribute-accessible objects."""

    def __init__(self, chunks: list[Any]) -> None:
        self._chunks = chunks

    def __iter__(self) -> Iterator[Any]:
        for chunk in self._chunks:
            yield Replayed.wrap(chunk)

    def __enter__(self) -> ReplayStream:
        return self

    def __exit__(self, *exc: Any) -> None:
        return None

    def close(self) -> None:
        return None


# ── Session ───────────────────────────────────────────────────────────────────


class Session:
    """One active run: either recording live calls or serving them from a cassette."""

    def __init__(
        self,
        run: Run,
        store: FileStore,
        *,
        cursor: ReplayCursor | None = None,
        policy: ReplayPolicy = ReplayPolicy.STRICT,
        live_tools: bool = False,
    ) -> None:
        self.run = run
        self.store = store
        self.cursor = cursor
        self.policy = policy
        self.live_tools = live_tools
        self._lock = threading.Lock()
        self._next_index = 0

    @property
    def replaying(self) -> bool:
        return self.cursor is not None

    def set_output(self, value: Any) -> None:
        """Record the run's final output (asserted by exported regression tests)."""
        self.run.final_output = json_safe(value)

    # ── The single interception point ────────────────────────────────────────

    def handle_call(
        self,
        *,
        kind: StepKind,
        provider: str,
        name: str,
        request: dict[str, Any],
        invoke: Callable[[], Any],
        serialize_response: Callable[[Any], tuple[Any, dict[str, int]]],
        reconstruct: Callable[[Step], Any],
        stream: bool = False,
    ) -> Any:
        fp = fp_mod.fingerprint(
            provider, {"name": name, "request": json.loads(fp_mod.canonicalize(request))}
        )
        if self.cursor is None or (kind is StepKind.TOOL_CALL and self.live_tools):
            if self.cursor is not None:
                # live_tools: keep the cursor in sync so trajectory checks hold.
                self._match_or_diverge(kind=kind, name=name, fp=fp, request=request)
            return self._execute(
                kind=kind,
                provider=provider,
                name=name,
                request=request,
                fp=fp,
                invoke=invoke,
                serialize_response=serialize_response,
                stream=stream,
            )
        return self._serve(
            kind=kind,
            provider=provider,
            name=name,
            request=request,
            fp=fp,
            reconstruct=reconstruct,
            stream=stream,
        )

    async def handle_call_async(
        self,
        *,
        kind: StepKind,
        provider: str,
        name: str,
        request: dict[str, Any],
        invoke: Callable[[], Any],
        serialize_response: Callable[[Any], tuple[Any, dict[str, int]]],
        reconstruct: Callable[[Step], Any],
    ) -> Any:
        """Async variant for non-streaming async client calls."""
        fp = fp_mod.fingerprint(
            provider, {"name": name, "request": json.loads(fp_mod.canonicalize(request))}
        )
        if self.cursor is None:
            index, started = self._reserve()
            t0 = time.perf_counter()
            try:
                result = await invoke()
            except Exception as exc:
                self._append_error(index, kind, provider, name, request, fp, started, t0, exc)
                raise
            response, usage = serialize_response(result)
            self._append(
                Step(
                    index=index,
                    kind=kind,
                    name=name,
                    provider=provider,
                    fingerprint=fp,
                    request=request,
                    response=response,
                    started_at=started,
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    usage=usage,
                )
            )
            return result
        return self._serve(
            kind=kind,
            provider=provider,
            name=name,
            request=request,
            fp=fp,
            reconstruct=reconstruct,
            stream=False,
        )

    # ── Record path ───────────────────────────────────────────────────────────

    def _execute(
        self,
        *,
        kind: StepKind,
        provider: str,
        name: str,
        request: dict[str, Any],
        fp: str,
        invoke: Callable[[], Any],
        serialize_response: Callable[[Any], tuple[Any, dict[str, int]]],
        stream: bool,
    ) -> Any:
        index, started = self._reserve()
        t0 = time.perf_counter()
        try:
            result = invoke()
        except Exception as exc:
            self._append_error(index, kind, provider, name, request, fp, started, t0, exc)
            raise

        if stream:

            def on_complete(chunks: list[Any]) -> None:
                dumped = [dump_response(c) for c in chunks]
                usage: dict[str, int] = {}
                for chunk in dumped:
                    usage |= extract_usage(chunk)
                    if isinstance(chunk, dict):
                        usage |= extract_usage({"usage": (chunk.get("message") or {}).get("usage")})
                self._append(
                    Step(
                        index=index,
                        kind=kind,
                        name=name,
                        provider=provider,
                        fingerprint=fp,
                        request=request,
                        started_at=started,
                        latency_ms=(time.perf_counter() - t0) * 1000,
                        usage=usage,
                        streamed=True,
                        chunks=dumped,
                    )
                )

            return RecordingStream(result, on_complete)

        response, usage = serialize_response(result)
        self._append(
            Step(
                index=index,
                kind=kind,
                name=name,
                provider=provider,
                fingerprint=fp,
                request=request,
                response=response,
                started_at=started,
                latency_ms=(time.perf_counter() - t0) * 1000,
                usage=usage,
            )
        )
        return result

    # ── Replay path ───────────────────────────────────────────────────────────

    def _serve(
        self,
        *,
        kind: StepKind,
        provider: str,
        name: str,
        request: dict[str, Any],
        fp: str,
        reconstruct: Callable[[Step], Any],
        stream: bool,
    ) -> Any:
        recorded = self._match_or_diverge(kind=kind, name=name, fp=fp, request=request)
        index, started = self._reserve()
        self._append(
            Step(
                index=index,
                kind=kind,
                name=name,
                provider=provider,
                fingerprint=fp,
                request=request,
                response=recorded.response,
                started_at=started,
                usage=recorded.usage,
                streamed=recorded.streamed,
                chunks=recorded.chunks,
                replayed=True,
            )
        )
        if stream or recorded.streamed:
            return ReplayStream(recorded.chunks or [])
        if recorded.error is not None:
            raise ReplayedCallError(recorded.error)
        return reconstruct(recorded)

    def _match_or_diverge(
        self, *, kind: StepKind, name: str, fp: str, request: dict[str, Any]
    ) -> Step:
        assert self.cursor is not None
        recorded, divergence = self.cursor.match(
            kind=kind, name=name, fp=fp, request=request, position=len(self.run.steps)
        )
        if divergence is not None:
            self.run.divergences.append(divergence)
            if self.policy is ReplayPolicy.STRICT or recorded is None:
                self._finish(RunStatus.FAILED, error=describe(divergence))
                raise ReplayDivergenceError(divergence, describe(divergence))
        assert recorded is not None
        return recorded

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def _reserve(self) -> tuple[int, Any]:
        with self._lock:
            index = self._next_index
            self._next_index += 1
        return index, utcnow()

    def _append(self, step: Step) -> None:
        with self._lock:
            self.run.steps.append(step)

    def _append_error(
        self,
        index: int,
        kind: StepKind,
        provider: str,
        name: str,
        request: dict[str, Any],
        fp: str,
        started: Any,
        t0: float,
        exc: Exception,
    ) -> None:
        self._append(
            Step(
                index=index,
                kind=kind,
                name=name,
                provider=provider,
                fingerprint=fp,
                request=request,
                error=f"{type(exc).__name__}: {exc}",
                started_at=started,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )
        )

    def _finish(self, status: RunStatus, error: str | None = None) -> None:
        if self.run.status is not RunStatus.IN_PROGRESS:
            return
        self.run.status = status
        self.run.error = error
        self.run.finished_at = utcnow()
        self.store.save(self.run)

    def close(self, error: BaseException | None = None) -> None:
        """Finalize the run: account for unplayed steps, set status, persist."""
        unplayed: list[Divergence] = []
        if self.cursor is not None and self.run.status is RunStatus.IN_PROGRESS:
            unplayed = self.cursor.unplayed()
            self.run.divergences.extend(unplayed)
        if error is not None:
            self._finish(RunStatus.FAILED, error=f"{type(error).__name__}: {error}")
            return
        if unplayed and self.policy is ReplayPolicy.STRICT:
            detail = "; ".join(describe(d) for d in unplayed[:3])
            self._finish(RunStatus.FAILED, error=f"unplayed recorded steps: {detail}")
            raise ReplayDivergenceError(unplayed[0], f"unplayed recorded steps:\n{detail}")
        self._finish(RunStatus.COMPLETED)


class ReplayedCallError(RuntimeError):
    """The recorded step being replayed originally raised an error."""


# ── Public entrypoint ─────────────────────────────────────────────────────────


class AgentRewind:
    """Record, rewind, and replay agent runs.

    Parameters
    ----------
    home : str | Path | None
        Cassette directory. Defaults to `$AGENTREWIND_HOME`, then `./.agentrewind`.
    """

    def __init__(self, home: Any = None, *, store: FileStore | None = None) -> None:
        self.store = store or FileStore(home)

    # ── Sessions ──────────────────────────────────────────────────────────────

    @contextmanager
    def session(
        self,
        name: str,
        *,
        mode: str | RunMode | None = None,
        run: str | None = None,
        policy: str | ReplayPolicy | None = None,
        live_tools: bool = False,
        meta: dict[str, str] | None = None,
    ):
        """Record by default; replays when `AGENTREWIND_MODE=replay` is set.

        Write your agent entrypoint with `session(...)` once, and the
        `agentrewind replay` CLI flips the same code into replay mode via
        environment variables. An entrypoint called by an exported test
        shares the enclosing replay. Only its owner closes the session.
        """
        parent = current_session()
        if parent is not None and parent.replaying:
            if mode is not None or run is not None or policy is not None or live_tools:
                raise ValueError("Cannot override an active replay from a nested session")
            yield parent
            return

        resolved_mode = RunMode(mode or os.environ.get("AGENTREWIND_MODE", "record"))
        if resolved_mode is RunMode.REPLAY:
            ref = run or os.environ.get("AGENTREWIND_RUN", "latest")
            resolved_policy = ReplayPolicy(policy or os.environ.get("AGENTREWIND_POLICY", "strict"))
            with self.replay(ref, policy=resolved_policy, live_tools=live_tools) as sess:
                yield sess
            return

        new_run = Run(run_id=new_run_id(), name=name, mode=RunMode.RECORD, meta=meta or {})
        sess = Session(new_run, self.store)
        with self._activate(sess) as active:
            yield active

    def record(self, name: str, **kwargs: Any):
        """Force-record a session regardless of environment mode."""
        return self.session(name, mode=RunMode.RECORD, **kwargs)

    @contextmanager
    def replay(
        self,
        run_ref: str = "latest",
        *,
        policy: str | ReplayPolicy = ReplayPolicy.STRICT,
        live_tools: bool = False,
    ):
        """Replay a recorded run: every LLM/tool call is served from the cassette."""
        source = self.store.load(run_ref)
        if source.schema_version != SCHEMA_VERSION:
            raise ValueError(
                f"Cassette schema {source.schema_version} cannot be replayed with "
                f"schema {SCHEMA_VERSION}; re-record the baseline. Original file is unchanged."
            )
        replay_run = Run(
            run_id=new_run_id(),
            name=source.name,
            mode=RunMode.REPLAY,
            source_run_id=source.run_id,
            meta=dict(source.meta),
        )
        sess = Session(
            replay_run,
            self.store,
            cursor=ReplayCursor(source.steps),
            policy=ReplayPolicy(policy),
            live_tools=live_tools,
        )
        with self._activate(sess) as active:
            yield active

    @contextmanager
    def _activate(self, sess: Session):
        from .instrument import install_patches

        install_patches()
        token = _current.set(sess)
        try:
            yield sess
        except BaseException as exc:
            sess.close(error=exc)
            raise
        else:
            sess.close()
        finally:
            _current.reset(token)

    # ── Capture APIs ──────────────────────────────────────────────────────────

    def tool(self, fn: Callable | None = None, *, name: str | None = None) -> Callable:
        """Decorator that records tool calls and serves them back on replay.

        On replay the wrapped function is **not executed** (no repeated side
        effects) unless the session was opened with `live_tools=True`. Replayed
        results come back as plain JSON data, so keep tool return values
        JSON-serializable.
        """

        def decorate(func: Callable) -> Callable:
            tool_name = name or func.__name__

            @functools.wraps(func)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                sess = current_session()
                if sess is None:
                    return func(*args, **kwargs)
                request = {"args": json_safe(list(args)), "kwargs": json_safe(kwargs)}
                return sess.handle_call(
                    kind=StepKind.TOOL_CALL,
                    provider="tool",
                    name=tool_name,
                    request=request,
                    invoke=lambda: func(*args, **kwargs),
                    serialize_response=lambda r: (json_safe(r), {}),
                    reconstruct=lambda step: step.response,
                )

            return wrapper

        return decorate(fn) if fn is not None else decorate

    def capture_llm(
        self, *, provider: str, request: dict[str, Any], call: Callable[[], Any]
    ) -> Any:
        """Manual capture for providers without built-in instrumentation.

        Parameters
        ----------
        provider : str
            Namespace for fingerprinting, e.g. "ollama" or "mock".
        request : dict[str, Any]
            JSON-serializable request payload (include "model" if you have one).
        call : Callable[[], Any]
            Zero-arg callable performing the real call.

        Returns
        -------
        Any
            The live response when recording; a `Replayed` wrapper on replay.
        """
        sess = current_session()
        if sess is None:
            return call()
        safe_request = json_safe(request)
        return sess.handle_call(
            kind=StepKind.LLM_CALL,
            provider=provider,
            name=str(safe_request.get("model", "unknown")),
            request=safe_request,
            invoke=call,
            serialize_response=lambda r: (
                (data := dump_response(r)),
                extract_usage(data),
            ),
            reconstruct=lambda step: Replayed.wrap(step.response),
        )
