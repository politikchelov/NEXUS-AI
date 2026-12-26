# Security notes

## Implemented protections

- Hub binds to loopback by default. Dashboard endpoints require a generated owner token from `data/admin.token` (or `NEXUS_ADMIN_TOKEN`); the token is not served to the browser.
- Pairing codes expire after five minutes and are single-use. Each paired device gets a separate random bearer token, stored as a hash by the hub.
- Agent endpoints require that device's bearer token. A device can only poll and report its own tasks.
- Tasks are capability-checked, argument-validated, and held until the owner approves them. Rejecting or approving a task is a separate, explicit dashboard action.
- Windows file actions stay inside the agent's explicitly configured workspace, follow resolved-path checks, and limit text reads to 256 KB.
- Uploads have a 10 MB limit, use generated disk names, and stay in the local data directory.
- Android reports an ongoing foreground notification while its polling service is active.

## Important limitations

- This is an early development version. It has no user accounts, multi-user roles, audit signatures, token revocation UI, backup/encryption-at-rest, or production hardening.
- The default is loopback-only. Binding to a LAN exposes the API to that network; HTTP provides no transport encryption. Use only a trusted network or VPN and configure TLS before remote access. Do not expose the port to the public internet.
- Dashboard token and device credentials are local files/preferences. The account running the agent must protect its own OS profile.
- A compromised hub or local account can enqueue/approve tasks. Keep the hub host and model runtime trusted.
- Ollama output and uploaded text are untrusted. The hub validates every action, but users should inspect action details before approving.
- Opening an HTTP(S) link may navigate to any URL. The exact URL is shown in the approval detail before execution.
- This agent cannot execute arbitrary shell commands or unrestricted Android actions; those are not silently enabled.

