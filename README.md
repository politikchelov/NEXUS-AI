# NEXUS AI

NEXUS AI is a free, open-source, local-first operator for a Windows computer and Android phone. It has one web control panel, a small FastAPI/SQLite hub, and separate device agents. The hub queues work; a device does nothing until the owner approves that exact action in the panel.

**This is the first usable foundation, not a finished autonomous assistant.** Supported device actions are intentionally narrow: Windows system information, browsing a configured workspace, reading a small text file there, and opening an HTTP(S) link; Android battery status and a short vibration. No remote shell, arbitrary filesystem access, screen capture, unattended writes, or hidden background actions are implemented.

## What works today

- Responsive Russian-language dashboard with device status, task history, approvals, and upload UI.
- One-time, five-minute device pairing codes; agents authenticate with unique bearer tokens.
- Windows Python agent with a fixed action allowlist and filesystem access confined to its configured workspace.
- Android foreground-service agent for battery status and a 250 ms vibration.
- Text command entry and browser speech recognition where the browser supports the Web Speech API.
- Up to 10 MB uploaded files stored locally. Recent text files can be provided as untrusted context to the configured model; binary files are stored and listed but are not interpreted.
- Optional Ollama planner using a locally running open model. Without Ollama, a small explicit Russian/English intent parser handles only the built-in actions.
- Dashboard APIs require a random owner token. Device tasks always start in `pending_approval`; only the dashboard owner can approve or reject them.

## Requirements

- Python 3.11+
- Windows 10/11 for the Windows agent; Android 8+ (API 26) for the native agent
- JDK 17+ and Android SDK 35 to build the Android app
- Optional: [Ollama](https://ollama.com/) and a locally installed model for natural-language planning

All components are open source and can run without a paid account or external AI API.

## Run the hub and web panel

From the repository root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
nexus
```

The panel is served at `http://127.0.0.1:8765`. On first startup, NEXUS creates `data/admin.token` (or `$NEXUS_DATA_DIR/admin.token`) with user-only permissions where supported. Paste its contents into the dashboard unlock dialog. Keep this token private.

On macOS/Linux, activate `.venv` with `source .venv/bin/activate`; the other commands are the same. To bind the hub to your LAN for paired devices, set `NEXUS_HOST=0.0.0.0` and `NEXUS_PORT=8765` before starting it, then use the host machine's LAN address in the agent. **Plain HTTP is not safe on an untrusted network or the public internet.** Use a trusted private network/VPN and a TLS reverse proxy for remote access; do not port-forward this prototype directly to the internet.

## Pair a Windows agent

1. In the dashboard choose **Подключить устройство** and copy the one-time code.
2. On the Windows computer, install NEXUS and run:

```powershell
python -m pip install -e .
nexus-agent --server http://127.0.0.1:8765 --pair-code 12345678
```

Use the hub computer's LAN IP instead of `127.0.0.1` when the agent runs on another machine. The agent creates `~/NexusWorkspace` by default; `--workspace C:\Users\you\NexusWorkspace` sets another root. It stores its bearer token under the current user's configuration directory and reuses it on later starts. Keep that file private; delete it to revoke local pairing and pair again. Stop the agent with `Ctrl+C`.

Only files inside that workspace can be listed or read by the agent. Paths are checked after resolving symlinks, and file reads are limited to 256 KB.

## Build and connect the Android agent

Open the `android/` directory in Android Studio (JDK 17, Android SDK 35), sync Gradle, and run the `app` configuration. The first launch asks for the server URL and one-time code. The emulator's host alias is `http://10.0.2.2:8765`; a physical phone needs the hub computer's LAN IP. Android keeps the pairing token locally and runs a visible foreground service with an ongoing notification. Use **Остановить агента** or the notification controls to stop it.

The Android client currently supports just `battery_status` and `vibrate`. Android permissions and foreground-service behavior are controlled by the OS; the app does not use Accessibility, screen capture, contacts, messages, or location.

## Optional local AI planner

Install Ollama, pull any compatible chat model, then set the model name in `.env`, for example:

```dotenv
NEXUS_OLLAMA_URL=http://127.0.0.1:11434
NEXUS_OLLAMA_MODEL=qwen2.5:7b
```

Restart `nexus` after changing the environment. The model only proposes allowlisted actions. Server-side validation runs on every proposal, and the task remains unexecutable until individually approved in the dashboard. Uploaded text and model output are untrusted; do not put secrets in uploads. With no model configured, the dashboard reports that the explicit local intent parser is being used.

## Tests

```sh
python -m pip install -e ".[dev]"
python -m pytest
```

Android builds can be checked in Android Studio or with `gradle -p android assembleDebug` when Android SDK 35 is installed.

## Architecture and security

See [docs/architecture.md](docs/architecture.md) for component boundaries, [docs/security.md](docs/security.md) for the current threat model, and [docs/comparison.md](docs/comparison.md) for a brief comparison with similar projects. The MIT license is in [LICENSE](LICENSE).

