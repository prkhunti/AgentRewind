"""Provider instrumentation — installed lazily when the first session opens.

Patches are global and idempotent; the patched methods check for an active
session and fall through to the original implementation when there is none,
so instrumented SDKs behave identically outside `with rec.session(...)`.
"""

from __future__ import annotations

_installed: list[str] | None = None


def install_patches() -> list[str]:
    """Patch every supported provider SDK that is importable. Returns names patched."""
    global _installed
    if _installed is not None:
        return _installed

    installed: list[str] = []
    from . import anthropic_patch, openai_patch

    if anthropic_patch.patch():
        installed.append("anthropic")
    if openai_patch.patch():
        installed.append("openai")

    _installed = installed
    return installed
