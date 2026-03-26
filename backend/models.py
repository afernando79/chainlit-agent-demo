from __future__ import annotations

from typing import Any
from pydantic import BaseModel


class RunRequest(BaseModel):
    message: str
    session_id: str


class PlanStep(BaseModel):
    id: str
    description: str
    tool: str
    args: dict[str, Any]


class RunResponse(BaseModel):
    type: str                        # plan | result | answer | cancelled
    # populated for type=plan
    plan_id: str | None = None
    steps: list[PlanStep] | None = None
    summary: str | None = None
    reasoning: str | None = None
    # populated for type=result | answer | cancelled
    message: str | None = None
