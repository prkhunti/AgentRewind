# Contributing

Issues and pull requests are welcome. Useful starting points include synthetic
cassette examples, parser/SDK compatibility tests, clearer error messages, and docs.
Discuss new capture surfaces in an issue before implementing a large adapter.

## Develop

Use Python 3.12 or newer. Create and activate a virtual environment named `.venv` in the checkout.

```sh
pip install -e ".[dev]"
make test lint typecheck
make format-check
```

Unit tests require no credentials, network, or Docker. Integration tests exercise
real SDKs against mock transports; no live API keys are required. Add a regression
test for bugs. Keep core runtime dependencies minimal. Follow AGENTS.md.

## Submit

Explain the user-visible problem, approach, compatibility changes, and checks run.
Use synthetic fixtures only. Never upload real prompts, keys, customer data, or
personal recordings in issues or PRs. New adapters must prove offline replay,
no-session pass-through, error handling, and request drift detection.

Any change to fingerprint semantics requires a cassette schema version decision
and migration/re-recording guidance. Maintainers review contributions; no response
or merge-time SLA is promised. Contributions are under the repository MIT license.
