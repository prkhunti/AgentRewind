# AgentRewind

Record an AI agent once, replay its captured calls offline and see exactly where a change affects the run.

[![CI](https://github.com/prkhunti/AgentRewind/actions/workflows/ci.yaml/badge.svg)](https://github.com/prkhunti/AgentRewind/actions/workflows/ci.yaml)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](infra/docker-compose.yaml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

AgentRewind saves a sequence of model and tool requests and responses in a local JSON
file called a **cassette**. Run your agent code again against that cassette to catch a
changed prompt, reordered call or different tool argument. Turn a useful recording into
a pytest regression test.

| Goal | Start here | Requirements |
| --- | --- | --- |
| Record and replay a five-step example | [CLI demo](#quick-start-cli-demo) | Python 3.12+ |
| Choose an LLM and replay offline | [Local Qwen](#record-with-free-local-qwen) or [hosted models](#choose-a-model) | Ollama or a provider key for recording |
| See why a prompt change fails | [Compare runs](#catch-a-prompt-change) | The built-in demo |
| Inspect calls in a browser | [Local viewer](#application-overview) | Python with `ui` or Docker Compose |
| Run an offline regression test | [Export to pytest](#export-a-pytest-regression-test) | Python with `testing` |
| Instrument your own code | [Python example](#record-your-own-agent) | Optional provider SDK for live calls |

![AgentRewind viewer with a five-step incident triage replay and a tool request and response side by side](docs/images/trace.png)

## Why AgentRewind

Suppose an agent investigates a checkout outage. Yesterday it fetched alerts and deploys.
Today it skips the deploy lookup. A final answer alone tells you little about where the
runs separated. Replay checks each captured request against yesterday's recording.
The first mismatch shows which input changed, even when the final wording looks similar.

## Key Features

- **Choose a model** for the demo with `--provider` and `--model`. Use free local Qwen, OpenAI, Anthropic or the default offline script.
- **Record** supported SDK calls, synchronous tools and custom model calls.
- **Replay** captured responses without calling the provider or rerunning decorated tools by default.
- **Compare** two runs by request fingerprint and inspect a unified diff of the first changed request.
- **Test** the sequence in strict mode and compare the final output when recorded.
- **Inspect** call order, latency, reported token counts, stream chunks, errors and results in a local viewer.

## Quick Start: CLI Demo

[Download the ZIP](https://github.com/prkhunti/AgentRewind/archive/refs/heads/main.zip)
and open a terminal in the extracted folder, or clone the repository.

```bash
git clone https://github.com/prkhunti/AgentRewind.git
cd AgentRewind
```

Use Python 3.12 or newer. Install from the checkout with `pip`. The example uses a
scripted model and two synthetic tools. After installation it runs offline without
an API key, account, database or Docker.

**macOS and Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install '.[ui,testing]'
agentrewind demo
agentrewind demo --replay latest
```

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[ui,testing]"
.\.venv\Scripts\agentrewind.exe demo
.\.venv\Scripts\agentrewind.exe demo --replay latest
```

Use those executable paths for subsequent commands if your environment is inactive.
For the smallest CLI installation, use `python -m pip install .` instead. The base
package depends only on Pydantic. The viewer and running pytest need their respective extras.

The first command records three model calls and two tool calls. The second should finish with

```text
steps replayed: 5   divergences: 0
replay clean - captured requests match the recording
```

Each run has a unique ID and its own file under `.agentrewind/runs/`. Keep this directory
private. Recordings can contain raw prompts, documents, tool results and errors.

## Record with free local Qwen

After the [Python setup](#quick-start-cli-demo), install [Ollama](https://ollama.com/download)
and start its desktop app or run `ollama serve` in another terminal. The first download
is about 1 GB. Inference runs on your machine and needs no provider key or per-call fee.
The base AgentRewind install is enough to record and replay.

```bash
ollama pull qwen2.5:1.5b-instruct
agentrewind demo --provider ollama --model qwen2.5:1.5b-instruct
agentrewind show latest
```

Copy the recording ID printed on the first line. The demo asks the model to plan an
investigation, interpret checkout alerts and summarize recent deployments. The demo
code calls two read-only synthetic tools in a fixed order. The three model responses
come from Ollama. Model wording and latency can vary.

You can now stop Ollama. Replace `ID` below with the recording ID. The last two commands
require the `testing` extra installed in the quick start.

```bash
agentrewind demo --replay ID
agentrewind diff ID latest
agentrewind export-test ID --entrypoint agentrewind.demo:main -o test_qwen.py
python -m pytest -q test_qwen.py
```

Expect five replayed steps, zero divergences and a passing test that compares the final
answer with the saved one. Use `agentrewind ui` to [inspect the timeline](#application-overview).
The recording includes the original messages and tool results. Keep it private.

## Choose a model

| Recording command | How to select the model |
| --- | --- |
| `agentrewind demo` | Offline script, no model download |
| `agentrewind demo --provider ollama` | Defaults to `qwen2.5:1.5b-instruct`. Pass `--model TAG` for another local tag from `ollama list`. |
| `agentrewind demo --provider openai --model MODEL_ID` | Set `OPENAI_API_KEY` and supply a Chat Completions model available to your account. |
| `agentrewind demo --provider anthropic --model MODEL_ID` | Set `ANTHROPIC_API_KEY` and supply a Messages model available to your account. |

Replace `MODEL_ID` or `TAG` with the desired identifier. Hosted recordings send the
conversation and synthetic tool results to the selected provider and may incur charges.
Set keys in your shell, never in the command arguments. The demo requires an explicit
provider for live recording and stops on failure without switching providers.

Replay reads the provider and model from the cassette. It needs no live credentials
or running server. To test a model change, run `agentrewind demo --replay ID --model changed-model`.
Strict replay should exit with code 1 at step zero. To compare two real answers, make a
fresh recording for each model and inspect the two IDs with `agentrewind diff A B`.

### Use a local model in Python

```python
from agentrewind import AgentRewind
from agentrewind.providers import chat

rec = AgentRewind()
with rec.session("local-summary") as session:
    answer = chat(
        rec,
        provider="ollama",
        model="qwen2.5:1.5b-instruct",
        messages=[{"role": "user", "content": "Summarize a synthetic checkout latency alert."}],
    )
    session.set_output(answer)
    print(answer)
```

Save this as `local_summary.py`. With Ollama running, use `python local_summary.py`
to record. Then run `agentrewind replay ID -- python local_summary.py` offline.
Keep the same model ID and input in your code for a matching replay. Calling `chat`
outside a session makes a live request.

## Catch a prompt change

Ask for a detailed timeline instead of the original short summary.

```bash
agentrewind demo --replay latest --variant
```

**Exit code 1 is expected here.** Strict replay stops at the first changed request.
The diff includes the original and modified system prompts.

```text
[mismatch] at replay step 0 (similarity 0.93)
--- recorded
+++ replayed
```

Retry the original prompt and inspect the first step. The demo uses the latest
completed demo recording, so the failed attempt cannot replace that baseline.

```bash
agentrewind demo --replay latest
agentrewind runs
agentrewind show latest --step 0
```

To compare **two recordings**, run `agentrewind demo --variant` without `--replay`.
Use `agentrewind runs` to find the two rows with mode `record`. Replace `BASE_ID` and
`VARIANT_ID` with their IDs.

```bash
agentrewind diff BASE_ID VARIANT_ID
```

The diff command exits 1 for a changed sequence and 0 for matching request fingerprints.
Matching requests can still have different responses. Inspect the outputs separately.

## Application overview

With the `ui` extra installed, run the viewer from the directory where you recorded the demo.

```bash
agentrewind ui
```

Open [http://127.0.0.1:7311](http://127.0.0.1:7311). Choose a run under **Runs**,
then expand `get_alerts` to inspect its arguments and result. Under **Diff**, select the
original and variant recordings and choose **Compare**. Use **Refresh** after recording
more runs. Stop the viewer with Ctrl+C.

### Docker viewer

Docker serves the viewer and mounts the checkout's `.agentrewind/` directory read-only.
Record the demo on the host first to populate the timeline. Stop any Python viewer using
port 7311. With Docker running and a recent Compose v2 installed, run

```bash
docker compose -f infra/docker-compose.yaml up -d --build --wait
```

Check [viewer health](http://127.0.0.1:7311/health) and open the same local URL.
Use `docker compose -f infra/docker-compose.yaml down` to stop. The host files remain.
With Make, the equivalent commands are `make up-build` and `make down`.
`make smoke` checks the service and runs an isolated demo inside the container.

The read-only API exposes `GET /api/runs`, `GET /api/runs/{ref}` and
`GET /api/diff?a=BASE_ID&b=VARIANT_ID`. The viewer has no authentication.
Keep it on loopback and protect access to the recordings.

## Export a pytest regression test

From the checkout, create a new standard demo recording immediately before exporting.
The following commands run a complete test with the bundled Python entrypoint.

```bash
agentrewind demo
agentrewind export-test latest --entrypoint agentrewind.demo:main -o test_triage.py
python -m pytest -q test_triage.py
```

Expect one passing test. The generated file pins the recording ID, replays in strict
mode and checks the saved final answer. Export refuses to overwrite an existing file.
Without `--entrypoint` it generates a template for you to complete.

For your own CI, use a zero-argument synchronous entrypoint that returns the result.
The test needs the corresponding cassette. Review an entirely synthetic fixture before
copying it into a dedicated fixture directory. See [cassette privacy](docs/cassette-privacy.md)
and the [pytest plugin](packages/agentrewind/testing.py) for custom fixtures.
The default local store is ignored by Git.

## Record your own agent

Save this self-contained example as `my_agent.py`. It uses one decorated tool and a
local stand-in for a model. Replace the callable with a provider request when ready.

```python
from __future__ import annotations

from agentrewind import AgentRewind

rec = AgentRewind()


@rec.tool
def get_status(service: str) -> str:
    """Return a synthetic status for the requested service."""
    return f"{service} is healthy"


def main() -> str:
    """Record or replay a status check."""
    with rec.session("status-check") as session:
        status = get_status("checkout")
        reply = rec.capture_llm(
            provider="local",
            request={"model": "status-v1", "prompt": status},
            call=lambda: {"text": f"Summary: {status}"},
        )
        answer = reply.get("text")
        session.set_output(answer)
        return answer


if __name__ == "__main__":
    print(main())
```

```bash
python my_agent.py
agentrewind replay latest -- python my_agent.py
```

The CLI starts your script again with replay settings. The Python control flow runs.
AgentRewind supplies the recorded tool result and model response. To exercise real
provider SDKs, follow the [OpenAI and Anthropic examples](examples/README.md).
Live recording requires credentials and can incur charges.

## CLI Reference

| Command | Purpose |
| --- | --- |
| `agentrewind demo --provider ollama --model TAG` | Record a synthetic incident with a local chat model |
| `agentrewind demo --replay ID` | Reuse recorded model and tool results offline |
| `agentrewind runs` | List records and replays, newest first |
| `agentrewind show ID` | Inspect the timeline, divergences and final output |
| `agentrewind show ID --step 0` | Print one step as JSON |
| `agentrewind replay ID -- python my_agent.py` | Run an entrypoint against a specific cassette |
| `agentrewind diff A B` | Align two sequences and find the first change |
| `agentrewind export-test ID --entrypoint my_agent:main` | Print generated pytest source |
| `agentrewind rm ID` | Permanently delete the selected local cassette |

Use a full ID or a unique prefix. Outside `demo --replay`, `latest` includes replays
and failed runs. Pin the original recording ID for repeatable tests.
Use `agentrewind --help` and `agentrewind COMMAND --help` for all options.

## Architecture

```mermaid
flowchart LR
    Agent[Python agent] --> Session[AgentRewind session]
    Session --> Capture[SDK hooks, tools or manual capture]
    Capture --> Mode{Mode}
    Mode -->|Record| Live[Execute and capture result]
    Live --> Store[(Local JSON cassettes)]
    Mode -->|Replay| Match[Match request fingerprint]
    Store --> Match
    Match -->|Match| Response[Return saved result]
    Match -->|Drift| Diff[Report divergence]
    Store --> Viewer[CLI and local viewer]
    Store --> Tests[Generated pytest]
```

## Supported Providers

| Integration | Captured surface | Replay scope |
| --- | --- | --- |
| Built-in text chat | `agentrewind.providers.chat` for Ollama, OpenAI and Anthropic | Synchronous text and reported token counts, no SDK required |
| OpenAI | `chat.completions.create` | Sync, async non-streaming and sync `stream=True` |
| Anthropic | `messages.create` | Sync, async non-streaming and sync `stream=True` |
| Custom providers | `rec.capture_llm(...)` | Synchronous callable with a serializable result |
| Tools | `@rec.tool` | Synchronous functions with JSON-compatible results |

The text helper uses manual capture. It records the request body, provider, model,
assistant text and available token counts. Connection details and authentication
headers stay outside the cassette. Other Ollama calls need explicit instrumentation.
SDKs are optional. See [compatibility](docs/compatibility.md) for tested versions.
Async streaming replay stops before contacting the provider. OpenAI Responses,
Anthropic `messages.stream()`, async tools and arbitrary HTTP calls are outside automatic capture.

## Environment Variables

The CLI reads process environment variables. [`.env.example`](.env.example) lists
the settings. Export them in your shell or configure your launcher to load them.

| Variable | Default | Purpose |
| --- | --- | --- |
| `AGENTREWIND_HOME` | `.agentrewind` | Store root. Override with `agentrewind --home DIR …` |
| `AGENTREWIND_MODE` | `record` | Default behavior of `rec.session()` |
| `AGENTREWIND_RUN` | `latest` | Source cassette for a replay session |
| `AGENTREWIND_POLICY` | `strict` | Stop on drift or use `lenient` to inspect further matches |
| `AGENTREWIND_FUZZY_THRESHOLD` | `0.85` | Minimum similarity for a fuzzy match |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Loopback HTTP origin for local Ollama recording |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | Unset | Used for recording with the corresponding provider |
| `OPENAI_MODEL`, `ANTHROPIC_MODEL` | Defaults in each example | Standalone SDK scripts only. The demo uses `--model`. |

## Development And Quality Checks

Use Python 3.12+ and Make from the repository root.

```bash
make venv
make lint format-check typecheck test
make demo
.venv/bin/python -m build
```

Without Make, install `python -m pip install -e '.[dev]'` in an activated virtual
environment and run `python -m pytest tests`. SDK tests use mock transports.

| Target | What it checks |
| --- | --- |
| `make qwen-smoke` | Live Qwen recording in a temporary store, offline replay, model and prompt changes, diff and exported pytest. Start Ollama and pull Qwen first. |
| `make test-unit` | Matching, storage, capture, tools and test generation |
| `make test-integration` | Mock SDK transports, CLI, generated test and viewer endpoints |
| `make test-eval` | Identical outputs and fingerprints across ten replays |
| `make dev-build` | Start the Docker viewer with source mounts and reload |
| `make help` | List available targets |

[CI](.github/workflows/ci.yaml) exercises Python 3.12–3.14, minimum and latest supported
SDK pairs, clean wheel installs on Linux and Windows, and Docker viewer startup.
The manual [Local Qwen replay workflow](https://github.com/prkhunti/AgentRewind/actions/workflows/qwen.yaml)
downloads the model on a fresh runner and runs `make PYTHON=python qwen-smoke`.
On a local machine the check uses the active Ollama server for recording, then
points replay at an unavailable port. It leaves your existing recordings alone.

## Troubleshooting

| Symptom | What to try |
| --- | --- |
| Command missing | Activate the installation environment or run `python -m agentrewind.cli --help`. |
| Ollama unavailable | Start Ollama, check `ollama list` and pull the exact local tag. Check `OLLAMA_BASE_URL` if you changed the port. |
| Hosted request fails | Check the key, model access and support for the selected API. Hosted model IDs are required. |
| Empty viewer | Run `agentrewind demo` in the same directory, check `AGENTREWIND_HOME` and choose **Refresh**. |
| Port 7311 occupied | Stop the other viewer or run `agentrewind ui --port 7312`. |
| First step mismatches | Check the original recording ID, model, prompt and tool arguments with `agentrewind show ID --step 0`. |
| Generated test cannot find its cassette | Restore the pinned fixture under `HOME/runs/` and check the generated `HOME` value. |
| Schema 1 rejected | Re-record the original agent under schema 2. Old files remain inspectable. |

## Repository Structure

```text
packages/agentrewind/   Installable SDK, CLI, matching, storage and pytest support
  providers.py          Explicit text capture for local and hosted models
  instrument/           OpenAI and Anthropic SDK hooks
  viewer/               Bundled browser interface
apps/api/               Docker viewer entrypoint
examples/               Optional live SDK agents
infra/                  Viewer image and Compose files
tests/                  Unit, integration and replay determinism suites
scripts/                Local server and wheel verification
docs/                   Design decisions, privacy, compatibility and release notes
.github/                CI, artifact workflow and contribution templates
```

## Architecture Notes

1. A fingerprint covers call identity and request content, including the model, messages,
   tool definitions and streaming mode. Volatile fields such as request IDs are excluded.
2. Replay checks the current position first. An exact match elsewhere flags an order change.
   A sufficiently similar request with the same kind and name flags a mismatch.
3. Strict mode stops on divergence. Lenient mode can continue for reordered or fuzzy
   matches. A missing response still stops replay. Unused steps are reported at close.

See the design decisions on [file storage](docs/adrs/adr-001-file-based-cassette-store.md)
and [matching](docs/adrs/adr-002-fingerprint-and-match-cascade.md).

## Status And Limitations

AgentRewind is an **alpha** developer tool. Install from this repository. Cassette
schema 2 requires recording new baselines for schema 1 runs. Existing schema 2
demo recordings without model metadata still replay with the original offline script.

Replay covers intercepted operations only. Uninstrumented code and tools explicitly
enabled with `live_tools=True` can still make requests or cause side effects.
A replay checks how your code uses recorded responses. It cannot predict a live model's
next answer or validate a tool implementation that was skipped.

Recordings are plain JSON with no automatic redaction. Never publish an unreviewed
store or expose the local viewer to a shared network.

## Project Policies

[Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) ·
[Security](SECURITY.md) · [Cassette privacy](docs/cassette-privacy.md) ·
[Roadmap](ROADMAP.md) · [Changelog](CHANGELOG.md) · [MIT license](LICENSE)

## Maintainer

[Prakash Khunti](https://github.com/prkhunti)
