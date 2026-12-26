from fastapi.testclient import TestClient

from nexus.main import create_app


def setup_client(tmp_path):
    app = create_app(tmp_path / "nexus.sqlite3", tmp_path / "uploads", ollama_model="")
    client = TestClient(app)
    client.headers.update({"X-Nexus-Token": app.state.admin_token})
    return client


def paired_device(client, platform="windows"):
    code = client.post("/api/pair-codes").json()["code"]
    response = client.post(
        "/api/agents/pair",
        json={"code": code, "name": f"test-{platform}", "platform": platform},
    )
    assert response.status_code == 200
    return response.json()


def test_actions_are_held_for_approval_and_polled_once(tmp_path):
    client = setup_client(tmp_path)
    device = paired_device(client)
    created = client.post(
        "/api/tasks",
        json={"agent_id": device["agent_id"], "action": "system_info", "payload": {}},
    )
    assert created.status_code == 200
    task_id = created.json()["id"]

    headers = {"Authorization": f"Bearer {device['token']}"}
    assert client.get(f"/api/agents/{device['agent_id']}/tasks", headers=headers).json() == []
    assert client.post(f"/api/tasks/{task_id}/approve").json()["status"] == "queued"
    tasks = client.get(f"/api/agents/{device['agent_id']}/tasks", headers=headers).json()
    assert len(tasks) == 1
    assert tasks[0]["action"] == "system_info"
    assert client.get(f"/api/agents/{device['agent_id']}/tasks", headers=headers).json() == []

    result = client.post(
        f"/api/agents/{device['agent_id']}/tasks/{task_id}/result",
        headers=headers,
        json={"result": {"system": "Windows"}},
    )
    assert result.json()["status"] == "completed"
    assert client.get("/api/tasks").json()[0]["result"] == {"system": "Windows"}


def test_pairing_code_is_single_use_and_agent_token_is_required(tmp_path):
    client = setup_client(tmp_path)
    code = client.post("/api/pair-codes").json()["code"]
    body = {"code": code, "name": "Phone", "platform": "android"}
    paired = client.post("/api/agents/pair", json=body)
    assert paired.status_code == 200
    assert client.post("/api/agents/pair", json=body).status_code == 401
    assert client.get(f"/api/agents/{paired.json()['agent_id']}/tasks").status_code == 401


def test_pairing_attempts_are_rate_limited(tmp_path):
    client = setup_client(tmp_path)
    body = {"code": "00000000", "name": "Bad actor", "platform": "android"}
    for _ in range(10):
        assert client.post("/api/agents/pair", json=body).status_code == 401
    assert client.post("/api/agents/pair", json=body).status_code == 429


def test_dashboard_endpoints_require_owner_token(tmp_path):
    app = create_app(tmp_path / "nexus.sqlite3", tmp_path / "uploads", ollama_model="")
    client = TestClient(app)
    assert client.get("/api/agents").status_code == 401
    assert client.post("/api/pair-codes").status_code == 401
    assert client.get("/api/status", headers={"X-Nexus-Token": "wrong"}).status_code == 401


def test_static_dashboard_assets_are_served(tmp_path):
    client = setup_client(tmp_path)
    page = client.get("/")
    assert page.status_code == 200
    assert "NEXUS AI" in page.text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/styles.css").status_code == 200


def test_invalid_capability_and_workspace_traversal_are_rejected(tmp_path):
    client = setup_client(tmp_path)
    android = paired_device(client, "android")
    assert client.post(
        "/api/tasks",
        json={"agent_id": android["agent_id"], "action": "open_url", "payload": {"url": "https://example.com"}},
    ).status_code == 400
    windows = paired_device(client)
    assert client.post(
        "/api/tasks",
        json={"agent_id": windows["agent_id"], "action": "read_file", "payload": {"path": "../secret.txt"}},
    ).status_code == 400
    assert client.post(
        "/api/tasks",
        json={"agent_id": windows["agent_id"], "action": "open_url", "payload": {"url": "file:///etc/passwd"}},
    ).status_code == 400


def test_command_parser_creates_unapproved_actions(tmp_path):
    client = setup_client(tmp_path)
    device = paired_device(client, "android")
    response = client.post(
        "/api/command",
        json={"agent_id": device["agent_id"], "command": "Проверь заряд батареи"},
    )
    assert response.status_code == 200
    assert response.json()["mode"] == "local-intent"
    tasks = client.get("/api/tasks").json()
    assert tasks[0]["action"] == "battery_status"
    assert tasks[0]["status"] == "pending_approval"


def test_upload_sanitizes_filename(tmp_path):
    client = setup_client(tmp_path)
    response = client.post("/api/uploads?filename=..%2Fnotes.txt", content=b"hello")
    assert response.status_code == 200
    assert response.json()["filename"] == "notes.txt"
    assert client.get("/api/uploads").json()[0]["filename"] == "notes.txt"


def test_upload_rejects_files_over_limit(tmp_path):
    client = setup_client(tmp_path)
    response = client.post("/api/uploads", content=b"x" * (10 * 1024 * 1024 + 1))
    assert response.status_code == 413


def test_agent_cannot_submit_oversized_result(tmp_path):
    client = setup_client(tmp_path)
    device = paired_device(client)
    task = client.post(
        "/api/tasks",
        json={"agent_id": device["agent_id"], "action": "system_info", "payload": {}},
    ).json()
    headers = {"Authorization": f"Bearer {device['token']}"}
    client.post(f"/api/tasks/{task['id']}/approve")
    client.get(f"/api/agents/{device['agent_id']}/tasks", headers=headers)
    response = client.post(
        f"/api/agents/{device['agent_id']}/tasks/{task['id']}/result",
        headers=headers,
        json={"result": {"data": "x" * (300 * 1024 + 1)}},
    )
    assert response.status_code == 413
