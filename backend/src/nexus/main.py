from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import secrets
import sqlite3
import sysconfig
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from nexus.capabilities import ACTION_DESCRIPTIONS, CAPABILITIES, parse_command, validate_action
from nexus.planner import plan_with_ollama
from nexus.schemas import CommandRequest, PairRequest, ResultRequest, TaskRequest

ROOT = Path(__file__).resolve().parents[3]
WEB_DIR = ROOT / "web"
if not WEB_DIR.is_dir():
    WEB_DIR = Path(sysconfig.get_path("data")) / "share" / "nexus-ai" / "web"
PAIR_CODE_TTL = timedelta(minutes=5)
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
load_dotenv(override=False)

def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def encode_time(value: datetime) -> str:
    return value.isoformat()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_app(
    database_path: Path | None = None,
    uploads_path: Path | None = None,
    ollama_url: str | None = None,
    ollama_model: str | None = None,
) -> FastAPI:
    data_dir = Path(os.getenv("NEXUS_DATA_DIR", "data")).resolve()
    db_path = database_path or data_dir / "nexus.sqlite3"
    upload_dir = uploads_path or data_dir / "uploads"
    model_url = (ollama_url or os.getenv("NEXUS_OLLAMA_URL", "http://127.0.0.1:11434")).rstrip("/")
    model_name = ollama_model if ollama_model is not None else os.getenv("NEXUS_OLLAMA_MODEL", "").strip()
    token_path = db_path.parent / "admin.token"
    token_hint = "NEXUS_ADMIN_TOKEN" if os.getenv("NEXUS_ADMIN_TOKEN") else str(token_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    upload_dir.mkdir(parents=True, exist_ok=True)
    admin_token = os.getenv("NEXUS_ADMIN_TOKEN", "")
    if not admin_token:
        if token_path.exists():
            admin_token = token_path.read_text(encoding="utf-8").strip()
        else:
            admin_token = secrets.token_urlsafe(32)
            token_path.write_text(admin_token, encoding="utf-8")
            try:
                token_path.chmod(0o600)
            except OSError:
                pass

    @contextmanager
    def connect():
        connection = sqlite3.connect(db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS agents (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                platform TEXT NOT NULL,
                token_hash TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pair_codes (
                code_hash TEXT PRIMARY KEY,
                expires_at TEXT NOT NULL,
                used INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                agent_id TEXT NOT NULL REFERENCES agents(id),
                action TEXT NOT NULL,
                payload TEXT NOT NULL,
                status TEXT NOT NULL,
                result TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS uploads (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                content_type TEXT NOT NULL,
                disk_name TEXT NOT NULL,
                size INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )

    app = FastAPI(title="NEXUS AI", version="0.1.0")
    app.state.connect = connect
    app.state.upload_dir = upload_dir
    app.state.model_url = model_url
    app.state.model_name = model_name
    app.state.admin_token = admin_token
    pair_failures: dict[str, list[float]] = {}

    def require_admin(token: str | None) -> None:
        if not token or not secrets.compare_digest(admin_token, token):
            raise HTTPException(status_code=401, detail=f"Enter the NEXUS dashboard token from {token_hint}")

    def agent_for_request(agent_id: str, authorization: str | None) -> sqlite3.Row:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Agent token required")
        token = authorization.removeprefix("Bearer ").strip()
        with connect() as db:
            agent = db.execute("SELECT * FROM agents WHERE id = ?", (agent_id,)).fetchone()
            if not agent or not secrets.compare_digest(agent["token_hash"], token_hash(token)):
                raise HTTPException(status_code=401, detail="Invalid agent credentials")
            db.execute("UPDATE agents SET last_seen = ? WHERE id = ?", (encode_time(utcnow()), agent_id))
            return agent

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    @app.get("/api/status")
    def status(x_nexus_token: str | None = Header(default=None)) -> dict[str, Any]:
        require_admin(x_nexus_token)
        with connect() as db:
            devices = db.execute("SELECT COUNT(*) FROM agents WHERE last_seen >= ?", (
                encode_time(utcnow() - timedelta(seconds=45)),
            )).fetchone()[0]
            pending = db.execute("SELECT COUNT(*) FROM tasks WHERE status = 'pending_approval'").fetchone()[0]
            return {"ok": True, "online_devices": devices, "pending_approvals": pending, "model": model_name or None}

    @app.post("/api/pair-codes")
    def create_pair_code(x_nexus_token: str | None = Header(default=None)) -> dict[str, Any]:
        require_admin(x_nexus_token)
        code = f"{secrets.randbelow(100_000_000):08d}"
        with connect() as db:
            db.execute("DELETE FROM pair_codes WHERE expires_at < ? OR used = 1", (encode_time(utcnow()),))
            db.execute(
                "INSERT INTO pair_codes(code_hash, expires_at) VALUES (?, ?)",
                (token_hash(code), encode_time(utcnow() + PAIR_CODE_TTL)),
            )
        return {"code": code, "expires_in_seconds": int(PAIR_CODE_TTL.total_seconds())}

    @app.post("/api/agents/pair")
    def pair_agent(body: PairRequest, request: Request) -> dict[str, Any]:
        platform = body.platform.lower()
        if platform not in CAPABILITIES:
            raise HTTPException(status_code=400, detail="Unsupported platform")
        token = secrets.token_urlsafe(32)
        agent_id = str(uuid.uuid4())
        now = encode_time(utcnow())
        source = request.client.host if request.client else "unknown"
        with connect() as db:
            row = db.execute(
                "SELECT code_hash FROM pair_codes WHERE code_hash = ? AND used = 0 AND expires_at > ?",
                (token_hash(body.code), now),
            ).fetchone()
            if not row:
                attempts = [stamp for stamp in pair_failures.get(source, []) if time.monotonic() - stamp < 60]
                if len(attempts) >= 10:
                    pair_failures[source] = attempts
                    raise HTTPException(status_code=429, detail="Too many pairing attempts; retry in one minute")
                attempts.append(time.monotonic())
                pair_failures[source] = attempts
                raise HTTPException(status_code=401, detail="Pairing code is invalid, expired, or already used")
            pair_failures.pop(source, None)
            db.execute("UPDATE pair_codes SET used = 1 WHERE code_hash = ?", (row["code_hash"],))
            db.execute(
                "INSERT INTO agents(id, name, platform, token_hash, last_seen, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (agent_id, body.name.strip(), platform, token_hash(token), now, now),
            )
        return {"agent_id": agent_id, "token": token, "capabilities": sorted(CAPABILITIES[platform])}

    @app.get("/api/agents")
    def list_agents(x_nexus_token: str | None = Header(default=None)) -> list[dict[str, Any]]:
        require_admin(x_nexus_token)
        now = utcnow()
        with connect() as db:
            rows = db.execute("SELECT id, name, platform, last_seen, created_at FROM agents ORDER BY created_at DESC").fetchall()
            return [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "platform": row["platform"],
                    "online": datetime.fromisoformat(row["last_seen"]) >= now - timedelta(seconds=45),
                    "last_seen": row["last_seen"],
                    "capabilities": sorted(CAPABILITIES[row["platform"]]),
                }
                for row in rows
            ]

    @app.post("/api/tasks")
    def create_task(body: TaskRequest, x_nexus_token: str | None = Header(default=None)) -> dict[str, Any]:
        require_admin(x_nexus_token)
        with connect() as db:
            agent = db.execute("SELECT platform FROM agents WHERE id = ?", (body.agent_id,)).fetchone()
            if not agent:
                raise HTTPException(status_code=404, detail="Device not found")
        payload = validate_action(agent["platform"], body.action, body.payload)
        task_id = str(uuid.uuid4())
        now = encode_time(utcnow())
        with connect() as db:
            db.execute(
                "INSERT INTO tasks(id, agent_id, action, payload, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (task_id, body.agent_id, body.action, json.dumps(payload), "pending_approval", now, now),
            )
        return {"id": task_id, "status": "pending_approval", "action": body.action}

    @app.post("/api/command")
    def command(body: CommandRequest, x_nexus_token: str | None = Header(default=None)) -> dict[str, Any]:
        require_admin(x_nexus_token)
        with connect() as db:
            agent = db.execute("SELECT platform FROM agents WHERE id = ?", (body.agent_id,)).fetchone()
            if not agent:
                raise HTTPException(status_code=404, detail="Device not found")
            upload_rows = db.execute("SELECT * FROM uploads ORDER BY created_at DESC LIMIT 10").fetchall()
        attachments = ""
        for upload in upload_rows:
            if upload["size"] > 512_000 or not upload["content_type"].startswith("text/"):
                continue
            try:
                text = (upload_dir / upload["disk_name"]).read_text("utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            attachments += f"\n[{upload['filename']}]\n{text[:3000]}\n"
        if model_name:
            actions = plan_with_ollama(body.command, agent["platform"], attachments, model_url, model_name)
            mode = "ollama"
        else:
            actions = parse_command(body.command, agent["platform"])
            mode = "local-intent"
        created = []
        for item in actions:
            if not isinstance(item, dict) or set(item) - {"action", "payload"}:
                raise HTTPException(status_code=502, detail="Planner returned an invalid action")
            action = item.get("action")
            payload = item.get("payload", {})
            if not isinstance(action, str) or not isinstance(payload, dict):
                raise HTTPException(status_code=502, detail="Planner returned an invalid action")
            safe_payload = validate_action(agent["platform"], action, payload)
            task_id = str(uuid.uuid4())
            now = encode_time(utcnow())
            with connect() as db:
                db.execute(
                    "INSERT INTO tasks(id, agent_id, action, payload, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (task_id, body.agent_id, action, json.dumps(safe_payload), "pending_approval", now, now),
                )
            created.append({"id": task_id, "action": action, "status": "pending_approval"})
        return {"mode": mode, "tasks": created, "message": "Все действия ожидают подтверждения."}

    @app.get("/api/tasks")
    def list_tasks(x_nexus_token: str | None = Header(default=None)) -> list[dict[str, Any]]:
        require_admin(x_nexus_token)
        with connect() as db:
            rows = db.execute(
                """SELECT tasks.*, agents.name AS agent_name, agents.platform
                   FROM tasks JOIN agents ON agents.id = tasks.agent_id
                   ORDER BY tasks.created_at DESC LIMIT 100"""
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "agent_id": row["agent_id"],
                    "agent_name": row["agent_name"],
                    "platform": row["platform"],
                    "action": row["action"],
                    "description": ACTION_DESCRIPTIONS.get(row["action"], row["action"]),
                    "payload": json.loads(row["payload"]),
                    "status": row["status"],
                    "result": json.loads(row["result"]) if row["result"] else None,
                    "error": row["error"],
                    "created_at": row["created_at"],
                }
                for row in rows
            ]

    @app.post("/api/tasks/{task_id}/approve")
    def approve_task(task_id: str, x_nexus_token: str | None = Header(default=None)) -> dict[str, str]:
        require_admin(x_nexus_token)
        with connect() as db:
            cursor = db.execute(
                "UPDATE tasks SET status = 'queued', updated_at = ? WHERE id = ? AND status = 'pending_approval'",
                (encode_time(utcnow()), task_id),
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=409, detail="Task is no longer awaiting approval")
        return {"status": "queued"}

    @app.post("/api/tasks/{task_id}/reject")
    def reject_task(task_id: str, x_nexus_token: str | None = Header(default=None)) -> dict[str, str]:
        require_admin(x_nexus_token)
        with connect() as db:
            cursor = db.execute(
                "UPDATE tasks SET status = 'rejected', updated_at = ? WHERE id = ? AND status = 'pending_approval'",
                (encode_time(utcnow()), task_id),
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=409, detail="Task is no longer awaiting approval")
        return {"status": "rejected"}

    @app.get("/api/agents/{agent_id}/tasks")
    def agent_tasks(agent_id: str, authorization: str | None = Header(default=None)) -> list[dict[str, Any]]:
        agent_for_request(agent_id, authorization)
        with connect() as db:
            row = db.execute(
                "SELECT * FROM tasks WHERE agent_id = ? AND status = 'queued' ORDER BY created_at LIMIT 1",
                (agent_id,),
            ).fetchone()
            if not row:
                return []
            now = encode_time(utcnow())
            cursor = db.execute(
                "UPDATE tasks SET status = 'running', updated_at = ? WHERE id = ? AND status = 'queued'",
                (now, row["id"]),
            )
            if cursor.rowcount == 0:
                return []
        return [{"id": row["id"], "action": row["action"], "payload": json.loads(row["payload"])}]

    @app.post("/api/agents/{agent_id}/tasks/{task_id}/result")
    def task_result(
        agent_id: str,
        task_id: str,
        body: ResultRequest,
        authorization: str | None = Header(default=None),
    ) -> dict[str, str]:
        agent_for_request(agent_id, authorization)
        serialized_result = json.dumps(body.result)
        if len(serialized_result.encode("utf-8")) > 300 * 1024:
            raise HTTPException(status_code=413, detail="Task result exceeds the 300 KB limit")
        with connect() as db:
            cursor = db.execute(
                """UPDATE tasks SET status = ?, result = ?, error = ?, updated_at = ?
                   WHERE id = ? AND agent_id = ? AND status = 'running'""",
                (
                    "failed" if body.error else "completed",
                    serialized_result,
                    body.error,
                    encode_time(utcnow()),
                    task_id,
                    agent_id,
                ),
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Running task not found")
        return {"status": "failed" if body.error else "completed"}

    @app.post("/api/uploads")
    async def upload_file(
        request: Request,
        filename: str = "upload.txt",
        x_nexus_token: str | None = Header(default=None),
    ) -> dict[str, Any]:
        require_admin(x_nexus_token)
        safe_name = Path(filename.replace("\\", "/")).name.strip()
        if not safe_name or safe_name in {".", ".."} or len(safe_name) > 180:
            raise HTTPException(status_code=400, detail="Invalid filename")
        contents = bytearray()
        async for chunk in request.stream():
            contents.extend(chunk)
            if len(contents) > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="File must be between 1 byte and 10 MB")
        if not contents:
            raise HTTPException(status_code=413, detail="File must be between 1 byte and 10 MB")
        upload_id = str(uuid.uuid4())
        extension = Path(safe_name).suffix[:20]
        disk_name = f"{upload_id}{extension}"
        (upload_dir / disk_name).write_bytes(contents)
        content_type = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
        created_at = encode_time(utcnow())
        with connect() as db:
            db.execute(
                "INSERT INTO uploads(id, filename, content_type, disk_name, size, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (upload_id, safe_name, content_type, disk_name, len(contents), created_at),
            )
        return {"id": upload_id, "filename": safe_name, "content_type": content_type, "size": len(contents)}

    @app.get("/api/uploads")
    def list_uploads(x_nexus_token: str | None = Header(default=None)) -> list[dict[str, Any]]:
        require_admin(x_nexus_token)
        with connect() as db:
            rows = db.execute("SELECT id, filename, content_type, size, created_at FROM uploads ORDER BY created_at DESC").fetchall()
        return [dict(row) for row in rows]

    return app


app = create_app()


def run() -> None:
    import uvicorn

    uvicorn.run(
        "nexus.main:app",
        host=os.getenv("NEXUS_HOST", "127.0.0.1"),
        port=int(os.getenv("NEXUS_PORT", "8765")),
        reload=False,
    )


if __name__ == "__main__":
    run()
