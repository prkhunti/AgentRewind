# SDK examples

Start with the [offline demo](../README.md#quick-start-cli-demo) to try recording,
replay and a generated test without provider access. The two scripts in this folder
make **live, potentially billable requests** when recording.

## Choose an example

From the checkout, activate a Python 3.12+ environment. Install only the SDK you
want to use along with AgentRewind. Provide its key through your shell environment.
Set `OPENAI_MODEL` or `ANTHROPIC_MODEL` in your shell to override the corresponding
script's default. Keep that model setting for replay or an exported test. Credentials
are only needed for recording. To use Qwen locally without a hosted SDK, follow the
[Ollama quick start](../README.md#record-with-free-local-qwen).

| Script | Install | Required for recording |
| --- | --- | --- |
| [OpenAI](openai_tool_agent.py) | `python -m pip install '.[testing]' 'openai>=3.16.2,<4'` | `OPENAI_API_KEY` |
| [Anthropic](anthropic_tool_agent.py) | `python -m pip install '.[testing]' 'anthropic>=1.7,<2'` | `ANTHROPIC_API_KEY` |

## Record and inspect

Run one script, then find the ID of its recording.

```bash
python examples/anthropic_tool_agent.py
agentrewind runs
agentrewind show latest
```

## Replay and test

Replace `ID` with the original recording ID. Use the same SDK version for replay.
The example supplies a placeholder key for offline client construction.

```bash
agentrewind replay ID -- python examples/anthropic_tool_agent.py
agentrewind export-test ID -o test_bike_agent.py --entrypoint examples.anthropic_tool_agent:main
python -m pytest -q test_bike_agent.py
```

For OpenAI, use `examples/openai_tool_agent.py` and `examples.openai_tool_agent:main`.
The exported test opens a strict replay and the example's `rec.session(...)` uses
that same replay. Avoid explicit recording inside the test. Review the
[cassette privacy guide](../docs/cassette-privacy.md) before sharing any files.
