"""
Mock planner — mimics an ADK LlmAgent that reasons over a request and produces
a structured plan. Replace the body of `run()` with a real ADK runner call.

Real ADK equivalent:
    runner = Runner(agent=LlmAgent(model="gemini-2.0-flash", ...), ...)
    async for event in runner.run_async(user_id=..., session_id=..., new_message=...):
        if event.is_final_response():
            return parse_plan(event.content)
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any


@dataclass
class PlanStep:
    id: str
    description: str
    tool: str
    args: dict[str, Any]


@dataclass
class Plan:
    plan_id: str
    original_message: str
    reasoning: str
    steps: list[PlanStep]
    summary: str


class PlannerAgent:
    def __init__(self, model: str = "mock-gemini-2.0-flash"):
        self.model = model

    async def run(self, message: str, tweak: str | None = None) -> Plan:
        effective = f"{message} (adjusted: {tweak})" if tweak else message
        return Plan(
            plan_id=str(uuid.uuid4()),
            original_message=message,
            reasoning=self._mock_reasoning(effective),
            steps=self._mock_steps(effective),
            summary=f'Execute 4 steps to complete: "{effective[:80]}"',
        )

    # ── Mock internals — replace with real LLM output parsing ────────────────

    def _mock_reasoning(self, message: str) -> str:
        return (
            f'Analysing: "{message}"\n\n'
            "I need to validate inputs, gather relevant context, process the "
            "findings, then apply and verify the outcome. Each step gates the next."
        )

    def _mock_steps(self, message: str) -> list[PlanStep]:
        return [
            PlanStep("step-1", "Validate inputs and check preconditions", "validate_inputs", {"input": message[:60]}),
            PlanStep("step-2", "Fetch relevant context and data",         "fetch_context",   {"query": message[:60]}),
            PlanStep("step-3", "Process and analyse findings",            "process_data",    {"operation": "analyse"}),
            PlanStep("step-4", "Apply changes and verify results",        "apply_changes",   {"verify": True}),
        ]
