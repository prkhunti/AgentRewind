# ADR-002: Request fingerprints and the replay match cascade

## Status

Accepted — 2026-06-12

## Context

Replay has to answer one question per intercepted call: *which recorded step
is this?* Exact byte equality is too brittle (SDKs inject request ids,
timeouts, header noise) and pure positional matching is too blunt (an agent
that makes one extra call early would misalign every later step and produce
garbage divergence reports).

## Decision

### Fingerprints

Each call gets a 16-hex-char SHA-256 over `provider + canonical(request)`,
where `canonical()` is compact key-sorted JSON with **volatile top-level keys
removed**: `request_id`, `idempotency_key`, `extra_*`, `timeout`, `stream`,
`stream_options`, `user`, `metadata`.

- The provider name salts the hash so identical payloads to different
  providers never collide.
- `stream` is volatile on purpose: a streamed and non-streamed call with the
  same prompt should replay against each other.
- Volatile stripping happens only at the top level — a `metadata` key nested
  inside a message is content, not noise.

### Match cascade (per intercepted call)

1. **Exact at position** — fingerprint equals the next unconsumed recorded
   step → clean match, no divergence.
2. **Exact anywhere ahead** — same fingerprint at a later unconsumed step →
   serve it, emit an *order* divergence (kind `mismatch`, similarity 1.0).
3. **Fuzzy at position** — same step kind and name, and
   `SequenceMatcher.ratio()` over canonical encodings ≥ threshold (default
   0.85, `$AGENTREWIND_FUZZY_THRESHOLD`) → serve it, emit a `mismatch`
   divergence carrying a unified diff of the request.
4. **Unmatched** — emit an `unmatched` divergence. No response can be served,
   so this raises in every policy.

At session close, recorded steps never consumed become `unplayed`
divergences (strict policy fails the run).

### Policies

- `strict` (default, CI): any divergence raises `ReplayDivergenceError`
  immediately — the diff in the error message is the regression report.
- `lenient` (iteration): divergences of types 2–3 are logged and served, so
  one replay shows *all* drift at once.

## Consequences

- Renaming a tool or changing a model id is a *name* change, so fuzzy
  matching never masks it — it lands in bucket 4 and fails loudly. This is
  intentional.
- The fuzzy threshold trades sensitivity for noise; it is config, not code.
- Changing `VOLATILE_KEYS` changes every fingerprint and invalidates existing
  cassettes — such changes require a `SCHEMA_VERSION` bump.
- `SequenceMatcher` similarity is O(n²) worst-case on huge prompts; acceptable
  for a local dev tool, and only computed when exact matching already failed.

## Schema 2 update

Call identity now binds the explicit tool/model name. Extra body/query options and
streaming mode are semantic; they are no longer discarded. Old recordings cannot
recover discarded inputs and must be re-recorded for replay with schema 2.
