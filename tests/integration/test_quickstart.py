"""Run public workflows with synthetic data in a disposable cassette store."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from agentrewind import AgentRewind, FileStore, RunMode
from agentrewind.cli import main
from agentrewind.demo import record_demo
from agentrewind.server import create_app
from fastapi.testclient import TestClient


def test_demo_retry_uses_recording_after_divergence(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENTREWIND_HOME", str(tmp_path))
    assert main(["demo", "--replay"]) == 1
    assert "Run 'agentrewind demo' first" in capsys.readouterr().err
    assert main(["demo"]) == 0
    recorded = FileStore(tmp_path).latest()
    assert main(["demo", "--replay", "latest", "--variant"]) == 1
    assert "replay step 0" in capsys.readouterr().out
    assert main(["demo", "--replay", "latest"]) == 0
    assert FileStore(tmp_path).latest().source_run_id == recorded.run_id


def test_generated_test_uses_one_replay_and_never_calls_model(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENTREWIND_HOME", str(tmp_path / "runs-home"))
    assert main(["demo"]) == 0
    test = tmp_path / "test_demo.py"
    args = ["export-test", "latest", "--entrypoint", "agentrewind.demo:main", "-o", str(test)]
    assert main(args) == 0
    original = test.read_text()
    assert main(args) == 1
    assert test.read_text() == original
    (tmp_path / "conftest.py").write_text(
        "from agentrewind.demo import MockLLM\n"
        "def fail(*args, **kwargs):\n"
        "    raise AssertionError('Replay called the model')\n"
        "MockLLM.create = fail\n"
    )
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", test.name],
        env=dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1"),
        check=True,
        timeout=45,
    )
    replay, source = FileStore().list()
    assert replay.mode == RunMode.REPLAY
    assert replay.source_run_id == source.run_id
    assert len(replay.steps) == 5 and all(step.replayed for step in replay.steps)


def test_inner_record_cannot_switch_out_of_replay(tmp_path):
    rec = AgentRewind(tmp_path)
    with rec.record("empty") as source:
        pass
    with rec.replay(source.run.run_id):
        with pytest.raises(ValueError, match="active replay"):
            with rec.record("nested"):
                pytest.fail("unexpected recording")


def test_cli_replay_forwards_child_flags_and_policy(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTREWIND_HOME", str(tmp_path))
    recorded = record_demo(str(tmp_path))
    assert (
        main(
            [
                "replay",
                recorded.run_id,
                "--policy",
                "lenient",
                "--",
                sys.executable,
                "-m",
                "agentrewind.demo",
            ]
        )
        == 0
    )
    assert FileStore(tmp_path).latest().source_run_id == recorded.run_id


def test_viewer_can_still_open_valid_runs_with_invalid_json_present(tmp_path):
    store = FileStore(tmp_path)
    record_demo(str(tmp_path))
    (store.runs_dir / "broken.json").write_bytes(b"partial private data")
    with TestClient(create_app(store)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        response = client.get("/api/runs")
        assert len(response.json()) == 1
        assert response.headers["cache-control"] == "no-store"
        bad = client.get("/api/runs/broken")
        assert bad.status_code == 404 and "private data" not in bad.text
