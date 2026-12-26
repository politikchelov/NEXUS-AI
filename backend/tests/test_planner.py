import json

import pytest
from fastapi import HTTPException

from nexus import planner


class FakeResponse:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self):
        return json.dumps({"message": {"content": json.dumps(self.value)}}).encode()


def test_ollama_plans_are_bounded_and_returned_for_server_validation(monkeypatch):
    proposed = [{"action": "battery_status", "payload": {}}]
    monkeypatch.setattr(planner.urllib.request, "urlopen", lambda *_args, **_kwargs: FakeResponse(proposed))
    assert planner.plan_with_ollama("check charge", "android", "", "http://localhost:11434", "local-model") == proposed


def test_ollama_plan_with_too_many_actions_is_rejected(monkeypatch):
    proposed = [{"action": "battery_status", "payload": {}}] * 6
    monkeypatch.setattr(planner.urllib.request, "urlopen", lambda *_args, **_kwargs: FakeResponse(proposed))
    with pytest.raises(HTTPException) as error:
        planner.plan_with_ollama("do everything", "android", "", "http://localhost:11434", "local-model")
    assert error.value.status_code == 502
