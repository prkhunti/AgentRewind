# CLAUDE.md

This file provides guidance to Claude Code when working with this repository.

## Project

AgentRewind — record, rewind, and replay AI agent runs. A pip-installable dev
tool (not a service): cassette-based record/replay, divergence detection,
run diffing, pytest regression export, and a local viewer.

## How this repo deviates from the global conventions (deliberate)

- **No database.** Cassettes are plain JSON files under `.agentrewind/runs/`
  so they can be committed next to the tests that replay them
  (docs/adrs/adr-001). No Alembic, no `migrate`/`db-shell` targets.
- **Local-first, not Docker-first.** The primary artifact is the installable Python package.
  `make venv` is the dev path. Docker Compose exists only for the viewer.
- **Core has one dependency (pydantic).** Keep it that way — adoption friction
  is the enemy. FastAPI/uvicorn live behind the `[ui]` extra; the SDKs are
  dev-only (instrumentation imports them lazily and tolerates their absence).
- Build backend is `setuptools.build_meta` (the string in the global
  conventions file is not an importable backend).

## Key invariants

- `fingerprint.py::VOLATILE_KEYS` — changing what is volatile changes every
  fingerprint and silently breaks existing cassettes. Bump
  `schema.py::SCHEMA_VERSION` if cassette semantics change.
- Patched SDK methods must pass through untouched when
  `current_session()` is None — instrumentation must be invisible outside
  sessions (tested in tests/integration).
- Replay must never hit the network. Integration tests enforce this with
  httpx transports that raise on any request; keep that pattern for new
  providers.
- `@rec.tool` does NOT execute the wrapped function on replay (side effects
  are not repeated) unless the session has `live_tools=True`.
- Lifecycle code goes through `Session.close()` — it accounts for unplayed
  steps and persists the run exactly once.

## Common commands

```bash
make venv               # create .venv and install -e ".[dev]"
make test               # all tests (unit/integration/eval)
make test-unit          # fast, no SDKs exercised
make lint format typecheck
make demo               # record the offline demo agent
make ui                 # local viewer at :7311
```

## Layout

- `packages/agentrewind/` — the installable package (see README architecture)
- `apps/api/` — thin uvicorn entrypoint for the Docker viewer service
- `tests/unit|integration|eval/` — eval/ holds the replay-determinism suite
- `examples/` — runnable agents (Anthropic/OpenAI; need API keys to record,
  none to replay)
