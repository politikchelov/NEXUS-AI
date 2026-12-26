from typing import Any

from pydantic import BaseModel, Field


class PairRequest(BaseModel):
    code: str = Field(min_length=6, max_length=12)
    name: str = Field(min_length=1, max_length=80)
    platform: str


class TaskRequest(BaseModel):
    agent_id: str
    action: str
    payload: dict[str, Any] = Field(default_factory=dict)


class ResultRequest(BaseModel):
    result: dict[str, Any] = Field(default_factory=dict)
    error: str | None = Field(default=None, max_length=500)


class CommandRequest(BaseModel):
    agent_id: str
    command: str = Field(min_length=1, max_length=2000)
