"""Synthetic transport tests for model choice and offline replay."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest
from agentrewind import AgentRewind, FileStore, ReplayDivergenceError, RunStatus, providers
from agentrewind.cli import main
from agentrewind.demo import main as demo_entrypoint
from agentrewind.demo import record_demo, replay_demo


def _forbid(*args, **kwargs):
    pytest.fail("offline replay attempted a live model call")


@pytest.mark.parametrize("provider", ["ollama", "openai", "anthropic"])
def test_model_selection_capture_and_offline_replay(tmp_path, monkeypatch, provider):
    monkeypatch.setenv("AGENTREWIND_HOME", str(tmp_path))
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-private")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-private")
    connection = MagicMock()
    http = MagicMock(return_value=connection)
    monkeypatch.setattr(providers, "HTTPConnection", http)
    monkeypatch.setattr(providers, "HTTPSConnection", http)
    response = connection.getresponse.return_value
    response.status = 200
    body = {
        "ollama": {
            "message": {"content": "summary"},
            "done": True,
            "prompt_eval_count": 10,
            "eval_count": 4,
        },
        "openai": {
            "choices": [{"message": {"content": "summary"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 4},
        },
        "anthropic": {
            "content": [{"type": "text", "text": "summary"}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 10, "output_tokens": 4},
        },
    }[provider]
    response.read.return_value = json.dumps(body).encode()
    assert main(["demo", "--provider", provider, "--model", "chosen-model"]) == 0
    source = FileStore(tmp_path).latest()
    assert source.schema_version == 2
    assert source.meta == {"provider": provider, "model": "chosen-model"}
    assert "synthetic-private" not in source.model_dump_json()
    assert source.final_output == "summary"
    assert [s.provider for s in source.steps] == [provider, "tool", provider, "tool", provider]
    assert connection.request.call_count == 3
    for step, call in zip(source.steps[::2], connection.request.call_args_list, strict=True):
        method, path, raw, headers = call.args
        assert method == "POST"
        assert step.name == "chosen-model"
        assert step.request == json.loads(raw)
        assert step.usage == {"input_tokens": 10, "output_tokens": 4}
        if provider == "ollama":
            assert path == "/api/chat"
            assert "synthetic-private" not in str(headers)
        elif provider == "openai":
            assert path == "/v1/chat/completions"
            assert headers["Authorization"] == "Bearer synthetic-private"
        else:
            assert path == "/v1/messages"
            assert "system" in step.request and headers["x-api-key"] == "synthetic-private"
    assert "payments-sdk" in str(source.steps[-1].request)
    monkeypatch.setattr(providers, "_connect", _forbid)
    monkeypatch.delenv("OPENAI_API_KEY")
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    replay = replay_demo()
    assert replay.final_output == source.final_output
    assert all(s.replayed for s in replay.steps)
    with AgentRewind(tmp_path).replay(source.run_id):
        assert demo_entrypoint() == source.final_output
    for override in ({"model": "other-model"}, {"variant": True}):
        with pytest.raises(ReplayDivergenceError):
            replay_demo(**override)
    assert replay_demo().source_run_id == source.run_id


def test_live_variant_and_default_ollama_tag(tmp_path, monkeypatch):
    monkeypatch.setattr(providers, "_send", lambda *args: {"text": "local"})
    recorded = record_demo(str(tmp_path), provider="ollama", variant=True)
    assert recorded.steps[0].name == providers.QWEN_MODEL
    monkeypatch.setattr(providers, "_send", _forbid)
    assert replay_demo(str(tmp_path)).final_output == "local"
    with AgentRewind(tmp_path).replay(recorded.run_id):
        assert demo_entrypoint() == "local"


def test_scripted_cassette_without_metadata_still_replays(tmp_path):
    recorder = AgentRewind(tmp_path)
    original = record_demo(str(tmp_path))
    original.meta = {}
    recorder.store.save(original)
    assert replay_demo(str(tmp_path)).final_output == original.final_output


def test_live_failure_is_safe_and_preserves_previous_baseline(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENTREWIND_HOME", str(tmp_path))
    baseline = record_demo(str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-private")
    connection = MagicMock()
    connection.getresponse.return_value.status = 401
    connection.getresponse.return_value.read.return_value = b"secret-body"
    monkeypatch.setattr(providers, "HTTPSConnection", lambda *a, **kw: connection)
    assert main(["demo", "--provider", "openai", "--model", "example"]) == 1
    failed = FileStore(tmp_path).latest()
    assert failed.status == RunStatus.FAILED
    details = failed.model_dump_json() + capsys.readouterr().err
    assert "401" in details and "secret-body" not in details and "synthetic-private" not in details
    assert replay_demo().source_run_id == baseline.run_id


@pytest.mark.parametrize(
    "args",
    [
        ["--model", "implicit"],
        ["--provider", "ollama", "--model", "qwen:cloud"],
        ["--provider", "ollama", "--model", "qwen-cloud"],
        ["--provider", "openai"],
        ["--provider", "anthropic", "--model", "account-model"],
        ["--provider", "ollama"],
    ],
)
def test_bad_configuration_never_contacts_provider(tmp_path, monkeypatch, args):
    monkeypatch.setenv("AGENTREWIND_HOME", str(tmp_path))
    monkeypatch.setenv("OLLAMA_BASE_URL", "https://remote.invalid")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(providers, "HTTPConnection", _forbid)
    monkeypatch.setattr(providers, "HTTPSConnection", _forbid)
    assert main(["demo", *args]) == 1
