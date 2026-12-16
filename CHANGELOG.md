# Changelog

## Unreleased

- Select local Ollama, OpenAI or Anthropic for the triage demo and synchronous Python text calls.
- Replay the chosen model offline, including in generated pytest tests. Existing
  schema 2 fingerprints and scripted baselines remain compatible.
- Verify live Qwen capture and offline replay through an opt-in GitHub workflow.

## 0.1.0 — Source preview

Initial alpha: SDK/manual capture, synchronous tool recording, replay divergence
checks, CLI, local viewer, pytest integration, and regression-test generation.

The demo now retries against the latest completed demo recording. Generated tests
share the parent replay with default entrypoint sessions and protect existing
output files. The local viewer adds a responsive timeline, refresh and a health endpoint.
Cassette schema 2 is unchanged by these usability improvements.

- Cassette schema 2 includes call names, streaming mode, and extra body/query options in identity.
  Schema 1 remains readable but replay requires a new recording.
- Async streaming replay fails closed rather than invoking provider APIs.
- Store rejects path/glob references, symlinks, and mismatched embedded IDs;
  writes use private atomic temporary files (owner-only permissions).
- Docker viewer binds loopback, mounts data read-only, and filters Host headers.
- Viewer escapes cassette identifiers; generated test values are quoted safely.
- Base installs can export tests without pytest; explicit testing extra added.
- Updated Anthropic transport fixtures and documented supported SDK range.
