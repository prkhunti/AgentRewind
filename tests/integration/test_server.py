"""Viewer API endpoints."""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from agentrewind import FileStore  # noqa: E402
from agentrewind.demo import record_demo  # noqa: E402
from agentrewind.server import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def client(tmp_path):
    record_demo(str(tmp_path))
    record_demo(str(tmp_path), variant=True)
    return TestClient(create_app(FileStore(tmp_path)))


def test_list_runs(client):
    runs = client.get("/api/runs").json()
    assert len(runs) == 2
    assert {"run_id", "name", "steps", "divergences"} <= runs[0].keys()


def test_get_run_and_prefix_resolution(client):
    runs = client.get("/api/runs").json()
    full = client.get(f"/api/runs/{runs[0]['run_id']}").json()
    assert len(full["steps"]) == runs[0]["steps"]
    assert client.get("/api/runs/does-not-exist").status_code == 404


def test_diff_endpoint(client):
    runs = client.get("/api/runs").json()
    diff = client.get(f"/api/diff?a={runs[1]['run_id']}&b={runs[0]['run_id']}").json()
    assert diff["first_change_index"] is not None
    assert diff["entries"]


def test_index_serves_viewer(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "AgentRewind" in res.text
