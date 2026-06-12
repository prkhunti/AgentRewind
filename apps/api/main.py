"""Deployable entrypoint for the viewer service (Docker Compose)."""

from __future__ import annotations

from agentrewind.server import create_app

app = create_app()
