# Open-source readiness fixes — 2026-09-21

This is the historical September review of the original implementation.
For current setup and validation, see the [README](../README.md) and
[GitHub Actions results](https://github.com/prkhunti/AgentRewind/actions).
Package registry publication remains separate from source availability.

## Boundaries and strategy

- Replay identity now includes the tool/model name, provider-specific body/query
  options and streaming mode. Strict replay rejects another tool with identical
  arguments; exact matches also explicitly check names. Original wrong-tool
  reproduction now raises a divergence, while matching-tool replay still works.
- Both SDK async streaming patches raise during replay before invoking the original
  provider function. Tests cover strict/lenient replay with live_tools enabled and
  prove zero mock-transport calls. Outside-session streaming still reaches transport.
- FileStore is the shared confinement boundary for viewer, CLI and Python callers.
  Literal IDs exclude paths/globs; symlinks and filename/embedded-ID mismatches are
  rejected. Unique private temporary files replace predictable temporary paths.
  Tests prove outside-store reads fail through the diff endpoint, while valid IDs,
  prefixes, suffixes, latest lookup, and normal diffs remain supported.
- Viewer defaults do not create directories on read-only mounts. Empty stores remain
  usable. Docker binds loopback and mounts recordings read-only; host filtering and
  escaped cassette identifiers add viewer protections.
- Test code generation lives separately from the pytest plugin. Base-wheel export
  succeeds without pytest; generated values are quoted and entrypoints validated.
- Fingerprint semantics require schema 2. Schema 1 is inspectable but replay requires
  re-recording. Original cassette files are not rewritten.

## Changed areas

Implementation: recorder.py, replay.py, fingerprint.py, schema.py, store.py,
server.py, instrument/_common.py, both SDK patches, viewer/index.html, cli.py,
testing.py and new exporting.py under packages/agentrewind.

Packaging/automation: pyproject.toml, infra/docker-compose.yaml, CI and release
artifact workflows, scripts/wheel-smoke.py. Tests: fingerprint coverage, Anthropic
HTTP transport fixture, and tests/integration/test_release_boundaries.py.

Documentation: README, AGENTS, CONTRIBUTING, SECURITY, CODE_OF_CONDUCT, ROADMAP,
CHANGELOG, issue/PR templates, compatibility/privacy/releasing docs and fingerprint ADR.

## Verification gates

1. Syntax/import/static checks: compileall passed; Ruff lint passed; Ruff format
   check passed (34 files); mypy passed (16 source files); git diff --check passed.
2. Focused reproductions and controls: traversal, absolute refs, glob refs, symlinks,
   spoofed IDs, host rejection, empty read-only stores, wrong-tool replay, changed
   extra-body parameters, unsupported async streaming and unsafe codegen inputs all
   covered by passing regression tests. Normal store operations, offline replay,
   streaming and SDK no-session pass-through remain covered.
3. Owning package: `/tmp/agentrewind-review/bin/pytest -q` — **65 passed**.
   One upstream Starlette/AnyIO deprecation warning remains.
4. Distribution: `uv build --offline` built wheel and sdist; a clean base-only wheel
   install ran `scripts/wheel-smoke.py` from a temporary working directory — record,
   replay, deliberate divergence, and pytest-free export all passed. Wheel/sdist
   inspection found no local cassettes or .env. `docker compose -f
   infra/docker-compose.yaml config --quiet` passed.

Independent read-only review found no additional actionable bypass/regression.
Its environment lacked httpx2; all four async cases passed in the refreshed parent
validation environment with declared development dependencies.

## Scope of the September checks

No live provider requests were made in that review. Hosted CI, Docker container startup, other
Python versions, and registry publication were not exercised. SDK checks used
OpenAI 3.16.2 and Anthropic 1.7.0 with mock transports. The existing checkout virtual
environment may need `pip install -e ".[dev]"` to refresh dependencies.

Replay is not a process-wide network sandbox. Unsupported SDK endpoints and
explicit live tools remain outside its offline guarantee. Recordings are raw data;
new files use owner-only permissions, but no automatic redaction is claimed.
The store assumes a trusted local directory, not a hostile concurrent OS account.
Release artifact automation builds and checks distributions without publishing.
See the [release checklist](releasing.md) for package publishing steps.
