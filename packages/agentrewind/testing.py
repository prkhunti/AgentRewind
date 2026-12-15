"""pytest integration — replay cassettes as regression tests, no tokens burned.

Registered as a pytest plugin via the `pytest11` entry point, so installing
agentrewind makes the marker and fixture available everywhere::

    import pytest

    @pytest.mark.agentrewind("20260612-153001-a1b2c3", policy="strict")
    def test_triage_agent(agentrewind_replay):
        result = run_my_agent()
        assert agentrewind_replay.run.divergences == []
"""

from __future__ import annotations

import pytest

from .exporting import export_test as export_test
from .recorder import AgentRewind


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "agentrewind(run, policy='strict', home=None, live_tools=False): "
        "replay a recorded agent cassette around this test",
    )


@pytest.fixture
def agentrewind_replay(request: pytest.FixtureRequest):
    """Open a replay session for the cassette named in @pytest.mark.agentrewind."""
    marker = request.node.get_closest_marker("agentrewind")
    if marker is None:
        pytest.fail("agentrewind_replay requires @pytest.mark.agentrewind(<run ref>)")
    run_ref = marker.args[0] if marker.args else marker.kwargs.get("run", "latest")
    rec = AgentRewind(marker.kwargs.get("home"))
    with rec.replay(
        run_ref,
        policy=marker.kwargs.get("policy", "strict"),
        live_tools=marker.kwargs.get("live_tools", False),
    ) as session:
        yield session
