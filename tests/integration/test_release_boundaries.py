"""Regression coverage for release-readiness boundary failures."""

from __future__ import annotations

import pytest
from agentrewind import AgentRewind, ReplayDivergenceError
from agentrewind.exporting import export_test
from agentrewind.schema import Run
from agentrewind.server import create_app
from agentrewind.store import FileStore, RunNotFoundError
from fastapi.testclient import TestClient


def test_tool_identity_and_parameter_drift(tmp_path):
    rec = AgentRewind(tmp_path)

    @rec.tool
    def read_balance(account):
        return "balance"

    @rec.tool
    def close_account(account):
        raise AssertionError("tool must not execute during replay")

    with rec.record("identity") as baseline:
        read_balance("account")
    with pytest.raises(ReplayDivergenceError):
        with rec.replay(baseline.run.run_id):
            close_account("account")
    with rec.replay(baseline.run.run_id):
        assert read_balance("account") == "balance"

    with rec.record("extra-body") as baseline:
        rec.capture_llm(provider="mock", request={"extra_body": {"top_k": 1}}, call=lambda: "ok")
    with pytest.raises(ReplayDivergenceError):
        with rec.replay(baseline.run.run_id):
            rec.capture_llm(
                provider="mock", request={"extra_body": {"top_k": 99}}, call=lambda: "bad"
            )


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
@pytest.mark.parametrize("policy", ["strict", "lenient"])
async def test_async_stream_replay_never_calls_transport(tmp_path, provider, policy):
    import anthropic
    import httpx
    import httpx2
    import openai

    transport_module = httpx if provider == "openai" else httpx2
    hits = []

    def handler(request):
        hits.append(request.url.path)
        return transport_module.Response(
            200, content=b"", headers={"content-type": "text/event-stream"}
        )

    transport = transport_module.AsyncClient(transport=transport_module.MockTransport(handler))
    if provider == "openai":
        client = openai.AsyncOpenAI(api_key="synthetic", http_client=transport)
        create = client.chat.completions.create
    else:
        client = anthropic.AsyncAnthropic(api_key="synthetic", http_client=transport)
        create = client.messages.create
    rec = AgentRewind(tmp_path)
    with rec.record("empty") as baseline:
        pass
    kwargs = dict(
        model="test", messages=[{"role": "user", "content": "hello"}], max_tokens=10, stream=True
    )
    try:
        with pytest.raises(RuntimeError, match="provider call blocked"):
            with rec.replay(baseline.run.run_id, policy=policy, live_tools=True):
                await create(**kwargs)
        assert hits == []
        # Instrumentation remains transparent outside an active session.
        stream = await create(**kwargs)
        await stream.close()
        assert len(hits) == 1
    finally:
        await client.close()


@pytest.mark.parametrize("ref", ["../outside", "/tmp/outside", "..\\outside", "*", "", "%2e%2e"])
def test_store_rejects_unsafe_references(tmp_path, ref):
    store = FileStore(tmp_path)
    for operation in (store.load, store.delete, store.path_for):
        with pytest.raises(RunNotFoundError):
            operation(ref)
    with pytest.raises(RunNotFoundError):
        store.save(Run(run_id=ref, name="bad"))


def test_viewer_confines_cassettes_and_rejects_host(tmp_path):
    store = FileStore(tmp_path / "store")
    outside = tmp_path / "outside.json"
    outside.write_text(Run(run_id="outside", name="private sentinel").model_dump_json())
    (store.runs_dir / "linked.json").symlink_to(outside)
    (store.runs_dir / "spoofed.json").write_text(outside.read_text())
    store.save(Run(run_id="safe", name="safe"))
    assert [run.run_id for run in store.list()] == ["safe"]
    with TestClient(create_app(store)) as client:
        for ref in (str(outside.with_suffix("")), "../outside", "linked", "spoofed", "*"):
            assert client.get("/api/diff", params={"a": ref, "b": "safe"}).status_code == 404
        assert client.get("/api/diff", params={"a": "safe", "b": "latest"}).status_code == 200
        assert client.get("/api/runs", headers={"host": "evil.example"}).status_code == 400
    with pytest.raises(RunNotFoundError):
        store.save(Run(run_id="linked", name="bad"))
    assert "private sentinel" in outside.read_text()
    assert store.path_for("safe").stat().st_mode & 0o777 == 0o600


def test_old_schema_cannot_silently_replay(tmp_path):
    rec = AgentRewind(tmp_path)
    rec.store.save(Run(run_id="old", name="old", schema_version=1))
    with pytest.raises(ValueError, match="re-record"):
        with rec.replay("old"):
            pass
    assert rec.store.load("old").schema_version == 1


def test_codegen_handles_untrusted_text():
    run = Run(run_id='bad"\nprint("injected")', name='"""\nprint("injected")')
    compile(export_test(run, entrypoint="example:main"), "<generated>", "exec")
    for invalid in ["example:main()", "x;print(1):main", "class:main"]:
        with pytest.raises(ValueError):
            export_test(run, entrypoint=invalid)


def test_empty_readonly_viewer_never_creates_store(tmp_path, monkeypatch):
    home = tmp_path / "absent"
    monkeypatch.setenv("AGENTREWIND_HOME", str(home))
    with TestClient(create_app()) as client:
        assert client.get("/api/runs").json() == []
        assert client.get("/api/runs/latest").status_code == 404
    store = FileStore(home, read_only=True)
    with pytest.raises(PermissionError):
        store.save(Run(run_id="safe", name="safe"))
    with pytest.raises(PermissionError):
        store.delete("safe")
    assert not home.exists()


def test_sdk_sanitizer_preserves_semantic_extras():
    from agentrewind.instrument._common import sanitize_kwargs

    options = {"extra_body": {"top_k": 1}, "extra_query": {"deployment": "test"}}
    assert sanitize_kwargs(options | {"extra_headers": {"Authorization": "secret"}}) == options
