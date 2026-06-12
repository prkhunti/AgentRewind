from __future__ import annotations

import pytest
from agentrewind.schema import Run
from agentrewind.testing import export_test


def _run() -> Run:
    return Run(run_id="20260612-100000-abc123", name="incident triage demo")


def test_export_without_entrypoint_compiles_and_stubs():
    source = export_test(_run())
    compile(source, "<generated>", "exec")
    assert "20260612-100000-abc123" in source
    assert "NotImplementedError" in source
    assert "def test_replay_incident_triage_demo" in source


def test_export_with_entrypoint():
    source = export_test(_run(), entrypoint="my_agent.main:run", home=".agentrewind")
    compile(source, "<generated>", "exec")
    assert "from my_agent.main import run" in source
    assert "result = run()" in source
    assert "final_output" in source


def test_export_rejects_bad_entrypoint():
    with pytest.raises(ValueError):
        export_test(_run(), entrypoint="not-a-valid-entrypoint")
