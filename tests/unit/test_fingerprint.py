from __future__ import annotations

from agentrewind.fingerprint import canonicalize, fingerprint, request_diff, similarity


def test_fingerprint_stable_across_key_order():
    a = {"model": "m", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 64}
    b = {"max_tokens": 64, "messages": [{"role": "user", "content": "hi"}], "model": "m"}
    assert fingerprint("anthropic", a) == fingerprint("anthropic", b)


def test_volatile_keys_excluded():
    base = {"model": "m", "messages": []}
    noisy = base | {"timeout": 30, "request_id": "abc", "metadata": {"x": 1}}
    assert fingerprint("openai", base) == fingerprint("openai", noisy)


def test_provider_salts_namespace():
    payload = {"model": "m", "messages": []}
    assert fingerprint("anthropic", payload) != fingerprint("openai", payload)


def test_content_changes_fingerprint():
    a = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}
    b = {"model": "m", "messages": [{"role": "user", "content": "hello"}]}
    assert fingerprint("anthropic", a) != fingerprint("anthropic", b)


def test_similarity_bounds():
    a = {"model": "m", "messages": [{"role": "user", "content": "summarize the alerts"}]}
    b = {"model": "m", "messages": [{"role": "user", "content": "summarize the alerts!"}]}
    c = {"model": "other", "messages": [{"role": "user", "content": "completely different"}]}
    assert similarity(a, a) == 1.0
    assert similarity(a, b) > 0.9
    assert similarity(a, c) < similarity(a, b)


def test_canonicalize_handles_non_json_values():
    assert "PosixPath" in canonicalize({"p": __import__("pathlib").Path("/tmp")}) or "/tmp" in (
        canonicalize({"p": __import__("pathlib").Path("/tmp")})
    )


def test_request_diff_truncates():
    a = {"messages": [{"content": f"line {i}"} for i in range(100)]}
    b = {"messages": [{"content": f"LINE {i}"} for i in range(100)]}
    out = request_diff(a, b, limit=10)
    assert "more lines" in out


def test_response_mode_and_provider_options_are_semantic():
    base = {"model": "m", "messages": []}
    for extra in (
        {"stream": True},
        {"stream_options": {"include_usage": True}},
        {"extra_body": {"top_k": 1}},
        {"extra_query": {"deployment": "other"}},
    ):
        assert fingerprint("openai", base) != fingerprint("openai", base | extra)
