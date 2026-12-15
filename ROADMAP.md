# Roadmap

## Alpha release gates

- [x] Bind tool identity and provider-specific options into replay matching.
- [x] Reject unsupported async streaming during replay.
- [x] Confine cassette access and keep Docker viewer loopback-only.
- [x] Test base-wheel installation and dependency-free test generation.
- [x] Add contribution, security, and cassette-sharing guidance.
- [x] Set canonical links to [prkhunti/AgentRewind](https://github.com/prkhunti/AgentRewind).
- [ ] Verify PyPI ownership, configure trusted publishing and release environment.
- [x] Add Linux, Windows and Docker checks to [hosted CI](.github/workflows/ci.yaml).

## Next contribution areas

- Async streaming capture and deterministic replay for both SDKs.
- OpenAI Responses and Anthropic stream-manager instrumentation.
- Reviewed synthetic examples for LangGraph and agent frameworks.
- Cassette redaction/export with explicit proof of replay compatibility.
- Broader Python/SDK compatibility coverage and failure recordings.

These are proposals, not delivery commitments. A redacted cassette can change
request identity or responses: never silently label it equivalent to the original.
