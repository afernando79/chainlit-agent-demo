"""
Mock executor — mimics an ADK agent that carries out an approved plan.
Replace the body of `run()` with a real ADK runner call that streams
tool events and collects the final result.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any


@dataclass
class ExecutionResult:
    success: bool
    message: str
    history_digest: str      # compact summary written to DB for follow-up context
    details: dict[str, Any]


class ExecutorAgent:
    async def run(self, plan: dict[str, Any]) -> ExecutionResult:
        await asyncio.sleep(0.4)   # simulate LLM + tool round-trips

        n = len(plan.get("steps", []))
        summary = plan.get("summary", "task")

        return ExecutionResult(
            success=True,
            message=f"All {n} steps completed successfully.",
            history_digest=f"Executed: {summary} — {n}/{n} steps succeeded.",
            details={"steps_completed": n, "steps_total": n, "duration_ms": 412},
        )
