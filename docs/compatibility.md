# Compatibility and replay scope

Python 3.12+. CI exercises Python 3.12, 3.13 and 3.14. The core requires Pydantic only.

| SDK | Declared development range | Verified local version | Captured method |
|---|---|---|---|
| OpenAI | >=3.16.2,<4 | 3.16.2 and 3.69.1 | chat.completions.create |
| Anthropic | >=1.7,<2 | 1.7.0 and 1.17.0 | messages.create |

CI tests the minimum pair and the newest resolved versions within these ranges.
This is not a promise that every intervening SDK version has been tested.
Anthropic 1.7 uses httpx2; OpenAI 3.16 uses httpx. Test transports match those SDKs.
Runtime SDKs are optional and imported lazily. Older SDK versions are unverified.

The optional `agentrewind.providers.chat` helper is separate from the SDK hooks.
It uses manual capture for non-streaming Ollama chat, OpenAI Chat Completions
and Anthropic Messages. It returns text and records available usage. Replay checks
the provider and payload, including the model ID. It does not need a client or key.
The Ollama adapter accepts loopback HTTP origins and local model tags.

Both SDK hooks support sync calls, async non-streaming calls, and sync streaming.
Async streaming recording passes through with a warning; replay raises before
provider invocation. Frameworks are covered only when they use captured methods.
OpenAI Responses, Anthropic stream managers, arbitrary HTTP, and async tools are
not covered. Tool functions must return JSON-serializable results. Default replay
stubs their implementation, so it does not test changes inside a tool body.

Cassette schema 2 requires re-recording older baselines; inspection remains available.
No automatic migration can recover provider options discarded by older recordings.
