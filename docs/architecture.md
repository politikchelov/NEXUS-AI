# Architecture

```text
Browser dashboard ── owner-token API ── FastAPI + SQLite hub
                                           │
                         approval queue ───┤
                                           ├── Windows agent (polling HTTPS/HTTP)
                                           └── Android foreground agent
                     Optional local Ollama planner
```

## Components

- `web/`: static, responsive control panel served by FastAPI and packaged with the Python distribution. It has no frontend build chain or runtime cloud dependency. Browser speech recognition is provided by the browser and is not guaranteed offline.
- `backend/src/nexus/main.py`: JSON API, owner-token checks, single-use pairing, task lifecycle, and upload persistence.
- `backend/src/nexus/capabilities.py`, `schemas.py`, and `planner.py`: device allowlists and argument validation, request models, and the optional Ollama adapter.
- `backend/src/nexus_agent.py`: desktop client/worker. Device credentials are saved separately from the repository. No shell is exposed.
- `android/`: native Kotlin Android application and visible foreground worker. It polls the same task API with a per-device token.
- `data/`: local SQLite database, generated dashboard token, and uploaded files. This directory is excluded from Git.

## Task lifecycle

1. Dashboard text is converted by Ollama or the limited local intent parser into one or more requested actions.
2. The hub checks the action against the paired device's capability allowlist and normalizes its arguments.
3. Each task is stored as `pending_approval`; device agents only poll `queued` tasks.
4. The owner approves or rejects the displayed task. Approval queues that one task.
5. The matching authenticated agent claims one task, runs its fixed action implementation, and reports a result.

The model never receives a tool capable of executing commands. It cannot change task state, bypass the allowlist, or approve its own plan.

## Extension points

- Add a platform capability in `CAPABILITIES`, validate its arguments in `validate_action`, expose it on the dashboard, then implement the matching action in that platform agent.
- Keep each action small, deterministic, and scoped. Add tests for malformed input, approval behavior, and platform-specific execution before advertising it.
- Keep provider integrations behind `plan_with_ollama`; avoid adding hosted services or paid API credentials as runtime requirements.

