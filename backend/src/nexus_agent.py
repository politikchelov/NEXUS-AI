from __future__ import annotations

import argparse
import json
import os
import platform
import stat
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any


def request_json(url: str, method: str = "GET", token: str | None = None, payload: dict[str, Any] | None = None) -> Any:
    headers = {"Accept": "application/json"}
    body = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=20) as response:
        content = response.read()
    return json.loads(content) if content else {}


def resolve_workspace(workspace: Path, relative_path: str) -> Path:
    root = workspace.resolve()
    target = (root / relative_path).resolve()
    if not target.is_relative_to(root):
        raise ValueError("Path escapes the configured workspace")
    return target


def execute(action: str, payload: dict[str, Any], workspace: Path) -> dict[str, Any]:
    if action == "system_info":
        return {
            "hostname": platform.node(),
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        }
    if action == "list_files":
        folder = resolve_workspace(workspace, payload.get("path", "."))
        if not folder.is_dir():
            raise ValueError("Requested folder does not exist")
        entries = []
        for item in sorted(folder.iterdir(), key=lambda entry: (not entry.is_dir(), entry.name.lower()))[:100]:
            entries.append({"name": item.name, "directory": item.is_dir(), "size": item.stat().st_size if item.is_file() else None})
        return {"workspace": str(workspace), "path": str(folder.relative_to(workspace.resolve())), "entries": entries}
    if action == "read_file":
        file_path = resolve_workspace(workspace, payload["path"])
        if not file_path.is_file():
            raise ValueError("Requested file does not exist")
        if file_path.stat().st_size > 256 * 1024:
            raise ValueError("File exceeds the 256 KB read limit")
        return {"path": str(file_path.relative_to(workspace.resolve())), "content": file_path.read_text(encoding="utf-8")}
    if action == "open_url":
        url = payload["url"]
        if urllib.parse.urlparse(url).scheme not in {"http", "https"}:
            raise ValueError("Only HTTP(S) links can be opened")
        if not webbrowser.open(url):
            raise RuntimeError("The operating system did not open the URL")
        return {"opened": url}
    raise ValueError("Unsupported action")


def main() -> None:
    parser = argparse.ArgumentParser(description="NEXUS AI Windows/Desktop device agent")
    parser.add_argument("--server", default="http://127.0.0.1:8765", help="NEXUS server URL")
    parser.add_argument("--pair-code", default="", help="One-time code displayed in the dashboard")
    parser.add_argument("--workspace", type=Path, default=Path.home() / "NexusWorkspace")
    parser.add_argument("--name", default=platform.node())
    parser.add_argument("--state-file", type=Path, default=None, help="Local path for paired agent credentials")
    args = parser.parse_args()
    server = args.server.rstrip("/")
    workspace = args.workspace.expanduser().resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    state_file = args.state_file or (
        Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData/Local")) / "NexusAI" / "agent.json"
        if os.name == "nt"
        else Path.home() / ".config" / "nexus-ai" / "agent.json"
    )
    if state_file.exists():
        credentials = json.loads(state_file.read_text(encoding="utf-8"))
        if credentials.get("server") != server:
            raise SystemExit(f"Saved credentials belong to {credentials.get('server')}; remove {state_file} to pair again.")
        agent_id, token = credentials["agent_id"], credentials["token"]
        print(f"Reusing saved pairing for {agent_id}.")
    else:
        if not args.pair_code:
            raise SystemExit("No saved pairing exists. Provide a one-time --pair-code from the dashboard.")
        paired = request_json(
            f"{server}/api/agents/pair",
            "POST",
            payload={"code": args.pair_code, "name": args.name, "platform": "windows"},
        )
        agent_id, token = paired["agent_id"], paired["token"]
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps({"server": server, "agent_id": agent_id, "token": token}), encoding="utf-8")
        try:
            state_file.chmod(stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
    print(f"Paired as {args.name} ({agent_id}). Workspace: {workspace}")
    print("Agent is active. Stop with Ctrl+C.")
    while True:
        try:
            tasks = request_json(f"{server}/api/agents/{agent_id}/tasks", token=token)
            for task in tasks:
                try:
                    result = execute(task["action"], task["payload"], workspace)
                    report = {"result": result}
                except Exception as exc:
                    report = {"result": {}, "error": str(exc)[:500]}
                request_json(
                    f"{server}/api/agents/{agent_id}/tasks/{task['id']}/result",
                    "POST",
                    token=token,
                    payload=report,
                )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            print(f"Connection/task error: {exc}")
        time.sleep(2)


if __name__ == "__main__":
    main()
