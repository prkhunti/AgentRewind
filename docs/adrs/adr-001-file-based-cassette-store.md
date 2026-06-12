# ADR-001: File-based cassette store (not a database)

## Status

Accepted — 2026-06-12

## Context

The portfolio's stack default is PostgreSQL + SQLAlchemy async + Alembic.
AgentRewind needs to persist recorded runs ("cassettes") and load them for
replay, diffing, and the viewer.

Two consumers shape the storage requirements:

1. **The regression-test workflow.** `agentrewind export-test` generates a
   pytest that replays a cassette in CI. That only works if the cassette can
   travel with the code — committed to git next to the test, reviewed in PRs,
   and readable on a CI runner with no services provisioned.
2. **First-run experience.** `pip install agentrewind && agentrewind demo`
   must work in under a minute. A database dependency (even SQLite with
   migrations) adds setup friction to a tool whose whole pitch is
   "wrap your agent in one line".

## Decision

Store each run as one pretty-printed JSON file at
`<home>/runs/<run_id>.json` (default home `./.agentrewind`, overridable via
`$AGENTREWIND_HOME`). Writes are atomic (tmp file + rename). Run ids are
time-sortable (`YYYYMMDD-HHMMSS-<hex>`), so directory listing gives
chronological order and unique-prefix lookup for the CLI.

The `FileStore` class is the single storage interface; everything else
(recorder, replay, diff, server) goes through it.

## Consequences

- Cassettes are git-committable, diffable in PRs, and work in CI with zero
  infrastructure. This is the feature, not a compromise.
- `list()` is O(n) over files — fine for a local dev tool (hundreds of runs),
  not for a multi-tenant service. A Postgres-backed store implementing the
  same interface is the roadmap path for team-shared cassettes.
- Cassettes contain full prompts and responses; secrets/PII redaction before
  commit is the user's responsibility until redaction helpers ship
  (see roadmap).
- `schema_version` is embedded in every cassette so a future format change
  can detect and migrate (or refuse) old files explicitly.
