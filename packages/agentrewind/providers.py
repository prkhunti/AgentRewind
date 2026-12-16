"""Small synchronous text adapters using the existing manual capture boundary."""

from __future__ import annotations

import json
import os
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from typing import Any
from urllib.parse import urlsplit

from .recorder import AgentRewind

QWEN_MODEL = "qwen2.5:1.5b-instruct"
PROVIDERS = ("ollama", "openai", "anthropic")


class ProviderError(ValueError):
    """A recording failed without exposing provider credentials or error bodies."""


def _validate(provider: str, model: str) -> None:
    if provider not in PROVIDERS:
        raise ProviderError("Choose ollama, openai or anthropic.")
    if not model or model != model.strip() or any(c.isspace() for c in model):
        raise ProviderError(f"Supply a model ID with --model for {provider}.")
    if provider == "ollama" and model.lower().endswith((":cloud", "-cloud")):
        raise ProviderError("Choose a local Ollama model tag.")


def _connect(provider: str) -> tuple[HTTPConnection, str, dict[str, str]]:
    # Created only in the recording callback. No endpoint or key comes from a cassette.
    headers = {"Content-Type": "application/json"}
    if provider == "ollama":
        url = urlsplit(os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"))
        if (
            url.scheme != "http"
            or url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or url.username is not None
            or url.path not in ("", "/")
            or url.query
            or url.fragment
        ):
            raise ProviderError("OLLAMA_BASE_URL must be a loopback HTTP origin.")
        return HTTPConnection(url.hostname, url.port or 11434, timeout=180), "/api/chat", headers

    key_name = f"{provider.upper()}_API_KEY"
    key = os.environ.get(key_name)
    if not key:
        raise ProviderError(f"Set {key_name} to record with {provider}.")
    if provider == "openai":
        headers["Authorization"] = f"Bearer {key}"
        return HTTPSConnection("api.openai.com", timeout=120), "/v1/chat/completions", headers
    headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    return HTTPSConnection("api.anthropic.com", timeout=120), "/v1/messages", headers


def _send(provider: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        conn, path, headers = _connect(provider)
        try:
            conn.request("POST", path, json.dumps(payload).encode(), headers)
            response = conn.getresponse()
            if response.status != 200:
                if provider == "ollama" and response.status == 404:
                    raise ProviderError("Ollama model unavailable. Run ollama pull for the tag.")
                raise ProviderError(
                    f"{provider} returned HTTP {response.status}. Check model access."
                )
            data = json.loads(response.read())
        finally:
            conn.close()
        usage = data.get("usage", {})
        if provider == "ollama":
            if data.get("done") is not True or data.get("done_reason") == "length":
                raise ProviderError("Ollama returned an incomplete answer.")
            text = data["message"]["content"]
            usage = {
                "input_tokens": data.get("prompt_eval_count"),
                "output_tokens": data.get("eval_count"),
            }
        elif provider == "openai":
            choice = data["choices"][0]
            if choice.get("finish_reason") != "stop":
                raise ProviderError("OpenAI returned an incomplete answer.")
            text = choice["message"]["content"]
        else:
            if data.get("stop_reason") != "end_turn":
                raise ProviderError("Anthropic returned an incomplete answer.")
            text = "\n".join(b["text"] for b in data["content"] if b["type"] == "text")
        if not isinstance(text, str) or not text.strip():
            raise ProviderError(f"{provider} returned empty text.")
        return {"text": text, "usage": usage}
    except ProviderError:
        raise
    except (OSError, HTTPException):
        hint = " Start Ollama and check OLLAMA_BASE_URL." if provider == "ollama" else ""
        raise ProviderError(f"Cannot reach {provider}.{hint}") from None
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError):
        # The recorder persists exception strings. Never include headers or response bodies.
        raise ProviderError(f"Invalid {provider} configuration or response.") from None


def chat(rec: AgentRewind, *, provider: str, model: str, messages: list[dict[str, str]]) -> str:
    """Capture a synchronous text completion or replay it without a client.

    Parameters
    ----------
    rec : AgentRewind
        Recorder for the current session. Outside a session, the request runs live.
    provider : str
        One of ollama, openai or anthropic.
    model : str
        Local model tag or hosted model identifier.
    messages : list[dict[str, str]]
        Text conversation with an optional leading system message.

    Returns
    -------
    str
        Assistant text. The captured response also includes token usage if available.
    """
    _validate(provider, model)
    payload: dict[str, Any] = {"model": model, "messages": messages, "stream": False}
    if provider == "ollama":
        payload.update(think=False, options={"temperature": 0, "num_predict": 512})
    elif provider == "anthropic":
        payload["max_tokens"] = 512
        if messages and messages[0]["role"] == "system":
            payload.update(system=messages[0]["content"], messages=messages[1:])
    else:
        payload["max_completion_tokens"] = 512
    result = rec.capture_llm(
        provider=provider, request=payload, call=lambda: _send(provider, payload)
    )
    return str(result["text"])
