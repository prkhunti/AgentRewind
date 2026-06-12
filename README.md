# ⏪ AgentRewind

**Record, rewind, and replay your AI agents.** Time-travel debugging and zero-cost regression tests for LLM agents.

[![CI](https://github.com/prakashkhunti/agentrewind/actions/workflows/ci.yaml/badge.svg)](https://github.com/prakashkhunti/agentrewind/actions/workflows/ci.yaml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Your agent fails on step 37 of 40. To debug it, you re-run the whole thing — again and again — burning tokens, waiting on the API, and hoping the failure even reproduces. Tracing tools show you *what happened*; none of them let you **run it again, exactly, for free**.

AgentRewind wraps your agent's LLM and tool calls and records every run as a **cassette** — a plain JSON file you can commit. Then it can:

- **Replay** the run offline: same code, same trajectory, **zero API calls, $0.00**
- **Catch divergences**: change a prompt, a model, or tool logic, and replay tells you the *first step* where behavior changed — with a unified diff of the request
- **Diff** any two runs step-by-step
- **Export** any run as a pytest regression test, so your CI can verify agent behavior **without burning a single token**
- **Inspect** everything in a local web viewer

It is framework-agnostic: if your agent calls the Anthropic or OpenAI SDK (directly or under LangGraph, the OpenAI Agents SDK, etc.), recording is automatic. Anything else plugs in through a one-line manual capture API.

```text
        record                    rewind                       assert
   ┌───────────────┐         ┌───────────────┐         ┌──────────────────┐
   │  agent run    │         │ cassette.json │         │ replay offline   │
   │  llm + tools  │ ──────▶ │ every request │ ──────▶ │ diff trajectories│
   │  (live, once) │         │ every response│         │ pytest in CI, $0 │
   └───────────────┘         └───────────────┘         └──────────────────┘
```

## Try it in 60 seconds (no API key needed)

```bash
pip install "agentrewind[ui]"

agentrewind demo                      # records a small offline agent run
agentrewind demo --replay latest      # replays it — offline, $0.00
agentrewind demo --replay latest --variant   # changed prompt → divergence caught
agentrewind ui                        # explore runs and diffs in the browser
```

The `--variant` replay fails with output like:

```text
[mismatch] at replay step 0 (similarity 0.93)
--- recorded
+++ replayed
@@ -1,7 +1,7 @@
 {
   "messages": [
     {
-      "content": "...produce a short root-cause summary and a recommended action.",
+      "content": "...produce a DETAILED root-cause report with a timeline and a recommended action.",
```

That's the whole idea: **a prompt change altered the trajectory, and replay caught it before production did.**

## Use it with a real agent

```python
from anthropic import Anthropic
from agentrewind import AgentRewind

rec = AgentRewind()
client = Anthropic()

@rec.tool                      # tool calls are recorded; on replay they are
def get_alerts(service: str):  # served from the cassette — side effects NOT repeated
    return fetch_alerts(service)

def main() -> str:
    with rec.session("incident-triage") as session:   # record by default
        ...  # your agent loop — every messages.create() is captured automatically
        session.set_output(answer)
    return answer
```

Record once, then rewind forever:

```bash
python my_agent.py                                  # records a cassette
agentrewind replay latest -- python my_agent.py     # same code, offline, $0.00
```

`agentrewind replay` flips the *same entrypoint* into replay mode via environment
variables — no code changes between record and replay.

## Regression tests for stochastic systems

The hard part of testing agents is that LLMs are nondeterministic. AgentRewind pins the nondeterminism: the cassette **is** the fixture.

```bash
agentrewind export-test latest -o tests/test_triage_regression.py \
    --entrypoint my_agent:main
```

generates a pytest that replays the cassette in strict mode — it fails if your agent's trajectory diverges from the recording (prompt drift, changed tool args, reordered calls, missing steps). Or use the bundled pytest plugin directly:

```python
import pytest

@pytest.mark.agentrewind("20260612-164038-568fce")
def test_triage_agent(agentrewind_replay):
    result = run_my_agent()
    assert agentrewind_replay.run.divergences == []
```

Commit the cassette (`.agentrewind/runs/<id>.json`) next to the test. CI replays it offline — fast, deterministic, free.

## How replay matching works

Every intercepted call gets a **fingerprint**: a stable hash of its semantic content (provider, model, messages, tools, sampling params), with volatile fields (request ids, timeouts, stream flags) excluded. During replay, each call is resolved through a match cascade:

1. **Exact** fingerprint at the current position → clean match
2. **Exact** fingerprint anywhere ahead → served, flagged as an order divergence
3. **Fuzzy** — same kind & name at the current position with request similarity ≥ 0.85 → served, flagged with a unified diff of what changed
4. **Unmatched** → divergence; strict policy raises, with the recorded-vs-actual diff

`--policy strict` (default) fails on any divergence — use it in CI. `--policy lenient` serves fuzzy matches and keeps going — use it while iterating on prompts to see *all* the divergences at once.

## CLI

| Command | What it does |
|---|---|
| `agentrewind demo` | Record/replay a built-in offline demo agent (no keys) |
| `agentrewind runs` | List recorded runs |
| `agentrewind show <run>` | Inspect a run's steps, tokens, divergences |
| `agentrewind replay <run> -- <cmd>` | Re-run your agent offline against a cassette |
| `agentrewind diff <a> <b>` | Align two runs, show the first divergence |
| `agentrewind export-test <run>` | Generate a pytest regression test |
| `agentrewind ui` | Local web viewer (timeline, call inspector, run diff) |
| `agentrewind rm <run>` | Delete a cassette |

Runs can be referenced by full id, unique prefix, or `latest`.

## How it compares

| | Langfuse / LangSmith | VCR.py / cassettes | **AgentRewind** |
|---|---|---|---|
| Trace LLM calls | ✅ | ❌ | ✅ |
| Replay a run offline | ❌ | HTTP-level only | ✅ agent-level (LLM + tools) |
| Tool calls recorded & stubbed | ❌ | ❌ | ✅ |
| Trajectory divergence detection | ❌ | exact-match only | ✅ match cascade + similarity |
| Step-level run diffing | ❌ | ❌ | ✅ |
| Export run → pytest regression test | ❌ | ❌ | ✅ |
| Hosted dashboard, prod observability | ✅ | ❌ | ❌ (local-first by design) |

They trace. **AgentRewind replays.** Use both: tracing for production observability, AgentRewind for debugging and CI.

## Supported today

- **Anthropic SDK** — `messages.create` sync + async, `stream=True` (sync)
- **OpenAI SDK** — `chat.completions.create` sync + async, `stream=True` (sync)
- **Any tool function** — via the `@rec.tool` decorator
- **Any other provider** — via `rec.capture_llm(provider=..., request=..., call=...)`

Replayed LLM responses are reconstructed as real SDK objects (`anthropic.types.Message`, `openai.types.chat.ChatCompletion`), so your agent code can't tell the difference.

## Architecture

```text
packages/agentrewind/
  recorder.py      session lifecycle, @tool decorator, capture_llm, stream wrappers
  instrument/      anthropic + openai client patches (installed lazily, pass-through
                   when no session is active)
  fingerprint.py   canonical request hashing + similarity
  replay.py        the match cascade
  store.py         cassette files: .agentrewind/runs/<id>.json — git-committable
  diffing.py       trajectory alignment (SequenceMatcher over fingerprints)
  testing.py       pytest plugin + regression-test codegen
  server.py        FastAPI viewer API (ui extra)
  viewer/          single-file web viewer
```

Design notes live in [docs/adrs/](docs/adrs/).

## Roadmap

- Async streaming capture; Anthropic `messages.stream()` manager; OpenAI Responses API
- Time-travel: `replay --until-step N` then drop into a REPL with full state
- Transparent HTTP proxy mode (record non-Python agents)
- First-class adapters/examples: LangGraph, OpenAI Agents SDK, Claude Agent SDK
- Optional Postgres store for team-shared cassettes
- Cassette redaction helpers (strip secrets/PII before committing)

## Development

```bash
make venv      # python3.12 venv + dev extras
make test      # unit + integration + eval (replay determinism)
make lint typecheck
make demo ui
```

## License

MIT © Prakash Khunti
