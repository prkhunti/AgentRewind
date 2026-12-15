# AgentRewind development

Follow the portfolio Python conventions and CLAUDE.md's documented lightweight
SDK exceptions. Keep deployable API entrypoints in apps/api and shared code in
packages/agentrewind. Core runtime dependency: Pydantic only; optional UI/testing
extras hold their own dependencies. No database or migration tooling is required.

Never read real local cassettes for development tests. Use synthetic fixtures.
Preserve strict replay identity, offline interception, and store confinement.
Run pytest, Ruff (lint and format check), mypy, and clean-wheel smoke tests.
Cassette semantic changes require an explicit schema version decision.
