# Examples

Each example is a small but real tool-using agent. The workflow is always the
same — and it's the whole product:

```bash
# 1. record once (needs the provider API key)
python examples/anthropic_tool_agent.py

# 2. inspect the cassette
agentrewind runs
agentrewind show latest

# 3. replay the exact same file — offline, no key, $0.00
agentrewind replay latest -- python examples/anthropic_tool_agent.py

# 4. now edit the prompt in the file and replay again:
#    strict replay fails at the first diverging step with a unified diff
agentrewind replay latest -- python examples/anthropic_tool_agent.py

# 5. pin the behavior as a CI regression test
agentrewind export-test latest -o test_bike_agent.py --entrypoint anthropic_tool_agent:main
```

| File | Provider | Shows |
|---|---|---|
| `anthropic_tool_agent.py` | Anthropic | tool-use loop, `@rec.tool`, offline replay |
| `openai_tool_agent.py` | OpenAI | function calling, `@rec.tool`, offline replay |

No keys at all? Run the built-in demo instead: `agentrewind demo`.
