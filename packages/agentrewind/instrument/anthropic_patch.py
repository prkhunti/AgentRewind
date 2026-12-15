"""Anthropic SDK instrumentation: `client.messages.create` (sync + async).

Streaming via `create(stream=True)` is recorded chunk-by-chunk and replayed as
an iterator of chunk objects. The `client.messages.stream(...)` helper (the
MessageStreamManager) is not yet intercepted — see the roadmap.
"""

from __future__ import annotations

import warnings
from typing import Any

from ..recorder import Replayed, current_session, dump_response, extract_usage
from ..schema import Step, StepKind
from ._common import sanitize_kwargs

PROVIDER = "anthropic"


def _serialize(result: Any) -> tuple[Any, dict[str, int]]:
    data = dump_response(result)
    return data, extract_usage(data)


def _reconstruct(step: Step) -> Any:
    try:
        from anthropic.types import Message

        return Message.model_validate(step.response)
    except Exception:  # noqa: BLE001 - SDK type drift falls back to generic wrapper
        return Replayed.wrap(step.response)


def patch() -> bool:
    try:
        from anthropic.resources.messages import AsyncMessages, Messages
    except ImportError:
        return False

    if getattr(Messages.create, "_agentrewind_patched", False):
        return True

    orig_create = Messages.create
    orig_async_create = AsyncMessages.create

    def patched_create(self: Any, *args: Any, **kwargs: Any) -> Any:
        sess = current_session()
        if sess is None:
            return orig_create(self, *args, **kwargs)
        return sess.handle_call(
            kind=StepKind.LLM_CALL,
            provider=PROVIDER,
            name=str(kwargs.get("model", "unknown")),
            request=sanitize_kwargs(kwargs),
            invoke=lambda: orig_create(self, *args, **kwargs),
            serialize_response=_serialize,
            reconstruct=_reconstruct,
            stream=bool(kwargs.get("stream")),
        )

    async def patched_async_create(self: Any, *args: Any, **kwargs: Any) -> Any:
        sess = current_session()
        if sess is None:
            return await orig_async_create(self, *args, **kwargs)
        if kwargs.get("stream"):
            if sess.replaying:
                raise RuntimeError("Async streaming replay is unsupported; provider call blocked")
            warnings.warn(
                "agentrewind: async streaming is not recorded yet; passing through",
                stacklevel=2,
            )
            return await orig_async_create(self, *args, **kwargs)
        return await sess.handle_call_async(
            kind=StepKind.LLM_CALL,
            provider=PROVIDER,
            name=str(kwargs.get("model", "unknown")),
            request=sanitize_kwargs(kwargs),
            invoke=lambda: orig_async_create(self, *args, **kwargs),
            serialize_response=_serialize,
            reconstruct=_reconstruct,
        )

    patched_create._agentrewind_patched = True  # type: ignore[attr-defined]
    patched_async_create._agentrewind_patched = True  # type: ignore[attr-defined]
    Messages.create = patched_create  # type: ignore[method-assign]
    AsyncMessages.create = patched_async_create  # type: ignore[method-assign]
    return True
