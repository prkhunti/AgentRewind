"""Request fingerprinting — the identity function behind the replay match cascade.

A fingerprint is a short stable hash of the *intent* of a call: provider, model,
messages, tools, and sampling parameters. Volatile fields (request ids, timeouts,
stream flags) are excluded so that semantically identical calls collide on
purpose. See docs/adrs/adr-002-fingerprint-and-match-cascade.md.
"""

from __future__ import annotations

import difflib
import hashlib
import json
from collections.abc import Mapping
from typing import Any

# Top-level request keys that vary between identical calls and must not affect
# identity. "stream" is volatile because a streamed and non-streamed call with
# the same prompt should replay against each other.
VOLATILE_KEYS = frozenset(
    {
        "request_id",
        "idempotency_key",
        "extra_headers",
        "extra_query",
        "extra_body",
        "timeout",
        "stream",
        "stream_options",
        "user",
        "metadata",
    }
)


def canonicalize(payload: Mapping[str, Any]) -> str:
    """Deterministic JSON encoding of a request with volatile top-level keys removed.

    Parameters
    ----------
    payload : Mapping[str, Any]
        The keyword arguments of an intercepted call.

    Returns
    -------
    str
        Compact, key-sorted JSON. Non-serializable values are stringified.
    """
    clean = {k: v for k, v in payload.items() if k not in VOLATILE_KEYS}
    return json.dumps(clean, sort_keys=True, separators=(",", ":"), default=str)


def fingerprint(provider: str, payload: Mapping[str, Any]) -> str:
    """Short stable identity hash for an intercepted call.

    Parameters
    ----------
    provider : str
        Namespace salt ("anthropic", "openai", "tool", ...), so identical
        payloads to different providers never collide.
    payload : Mapping[str, Any]
        The request keyword arguments.

    Returns
    -------
    str
        First 16 hex chars of a SHA-256 over the canonical encoding.
    """
    raw = f"{provider}:{canonicalize(payload)}".encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def similarity(a: Mapping[str, Any], b: Mapping[str, Any]) -> float:
    """Similarity ratio (0.0–1.0) between two requests' canonical encodings."""
    return difflib.SequenceMatcher(None, canonicalize(a), canonicalize(b)).ratio()


def pretty(payload: Mapping[str, Any]) -> str:
    """Human-readable canonical form, used in divergence details and diffs."""
    clean = {k: v for k, v in payload.items() if k not in VOLATILE_KEYS}
    return json.dumps(clean, sort_keys=True, indent=2, default=str)


def request_diff(expected: Mapping[str, Any], actual: Mapping[str, Any], limit: int = 60) -> str:
    """Unified diff between two requests, truncated to `limit` lines."""
    lines = list(
        difflib.unified_diff(
            pretty(expected).splitlines(),
            pretty(actual).splitlines(),
            fromfile="recorded",
            tofile="replayed",
            lineterm="",
        )
    )
    if len(lines) > limit:
        lines = lines[:limit] + [f"... ({len(lines) - limit} more lines)"]
    return "\n".join(lines)
