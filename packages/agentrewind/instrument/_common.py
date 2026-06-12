"""Shared helpers for provider patches."""

from __future__ import annotations

from typing import Any

from ..recorder import json_safe


def sanitize_kwargs(kwargs: dict[str, Any]) -> dict[str, Any]:
    """JSON-safe copy of call kwargs with SDK NotGiven sentinels dropped."""
    clean = {
        k: v
        for k, v in kwargs.items()
        if type(v).__name__ not in ("NotGiven", "Omit") and not k.startswith("extra_")
    }
    return json_safe(clean)
