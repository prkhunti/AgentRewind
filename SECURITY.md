# Security policy

This alpha project is a local, single-user developer tool. Only the current
main branch receives fixes; no security response SLA is promised.

## Report privately

Email prkhunti9727@gmail.com with the affected version, a synthetic reproduction,
and impact. Do not post credentials, personal cassettes, or exploit details in a
public issue before coordination. This address is the package maintainer contact.

## Boundaries

Replay must not invoke providers through supported intercepted methods. Unsupported
async streaming must fail before provider invocation in replay. AgentRewind is not
a process/network sandbox: uninstrumented endpoints and explicit live tools can
perform I/O. Use an OS/network sandbox if you need process-wide isolation.

Cassette references must stay inside the store; path traversal and symlink escapes
are rejected. The store directory must be controlled by the local user, not a
concurrently malicious OS account. Cassettes are untrusted data, not executable code.
Review generated test code and the agent entrypoint before execution.

The unauthenticated viewer must remain loopback-only. Docker mounts recordings
read-only. Host filtering does not replace authentication or a network firewall.
See docs/cassette-privacy.md for recording and sharing requirements.
