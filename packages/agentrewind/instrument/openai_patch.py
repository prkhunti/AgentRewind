"""OpenAI SDK instrumentation: `client.chat.completions.create` (sync + async).

Streaming via `create(stream=True)` is recorded chunk-by-chunk and replayed as
an iterator of chunk objects. The Responses API is on the roadmap.
"""

from __future__ import annotations

import warnings
from typing import Any

from ..recorder import Replayed, current_session, dump_response, extract_usage
from ..schema import Step, StepKind
from ._common import sanitize_kwargs

PROVIDER = "openai"


def _serialize(result: Any) -> tuple[Any, dict[str, int]]:
    data = dump_response(result)
    return data, extract_usage(data)


def _reconstruct(step: Step) -> Any:
    try:
        from openai.types.chat import ChatCompletion

        return ChatCompletion.model_validate(step.response)
    except Exception:  # noqa: BLE001 - SDK type drift falls back to generic wrapper
        return Replayed.wrap(step.response)


def patch() -> bool:
    try:
        from openai.resources.chat.completions import AsyncCompletions, Completions
    except ImportError:
        return False

    if getattr(Completions.create, "_agentrewind_patched", False):
        return True

    orig_create = Completions.create
    orig_async_create = AsyncCompletions.create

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
    Completions.create = patched_create  # type: ignore[method-assign]
    AsyncCompletions.create = patched_async_create  # type: ignore[method-assign]
    return True
