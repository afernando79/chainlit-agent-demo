"""
HITL Agent Backend — single /api/run endpoint.

All phase-transition logic lives here. The frontend is a thin rendering
client that sends messages and renders based on response.type.

Phase state machine (stored in Postgres / mock dict via db.py):

    idle
      └─ any message ──────────────► awaiting_approval
                                            │
                        ┌───────────────────┼─────────────────────┐
                        │                   │                      │
                    "proceed"           "tweak: …"            "cancel"
                        │                   │                      │
                    executing        awaiting_approval           idle
                        │
                     executed
                        │
              follow-up message
                        │
             ┌──────────┴──────────┐
          new task?             question?
             │                      │
    awaiting_approval            executed (stays)
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from agent.executor import ExecutorAgent
from agent.planner import PlannerAgent
from agent.responder import ResponderAgent
from db import SessionState, get_session, save_session
from models import PlanStep, RunRequest, RunResponse

app = FastAPI(title="HITL Agent Backend")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

planner = PlannerAgent()
executor = ExecutorAgent()
responder = ResponderAgent()


@app.post("/api/run", response_model=RunResponse)
async def run(req: RunRequest) -> RunResponse:
    state = await get_session(req.session_id)
    msg = req.message.strip()

    # ── idle: any new message triggers planning ───────────────────────────────
    if state.phase == "idle":
        plan = await planner.run(msg)
        state.phase = "awaiting_approval"
        state.plan = _serialise_plan(plan)
        await save_session(state)
        return _plan_response(state.plan)

    # ── awaiting_approval: proceed / tweak / cancel ───────────────────────────
    if state.phase == "awaiting_approval":
        if msg == "cancel":
            state.phase = "idle"
            state.plan = {}
            await save_session(state)
            return RunResponse(type="cancelled", message="Plan cancelled. No changes were made.")

        if msg == "proceed":
            state.phase = "executing"
            await save_session(state)
            result = await executor.run(state.plan)
            state.phase = "executed"
            state.history_digest = result.history_digest
            await save_session(state)
            return RunResponse(type="result", message=result.message)

        # Explicit "tweak: <instruction>" or any other free-text → treat as a revision
        tweak = msg[len("tweak:"):].strip() if msg.lower().startswith("tweak:") else msg
        plan = await planner.run(state.plan.get("original_message", msg), tweak=tweak)
        state.plan = _serialise_plan(plan)
        await save_session(state)
        return _plan_response(state.plan)

    # ── executing: guard against concurrent requests ─────────────────────────
    if state.phase == "executing":
        raise HTTPException(status_code=409, detail="Execution already in progress for this session.")

    # ── executed: classify follow-up as new task or direct answer ─────────────
    if state.phase == "executed":
        result = await responder.run(msg, state.history_digest)
        if result.needs_plan:
            plan = await planner.run(msg)
            state.phase = "awaiting_approval"
            state.plan = _serialise_plan(plan)
            await save_session(state)
            return _plan_response(state.plan)
        return RunResponse(type="answer", message=result.answer)

    raise HTTPException(status_code=500, detail=f"Unknown session phase: {state.phase!r}")


@app.get("/api/session/{session_id}")
async def get_session_state(session_id: str) -> dict:
    """Return the current phase and plan for a session (used by on_chat_resume)."""
    state = await get_session(session_id)
    return {"phase": state.phase, "plan": state.plan}


@app.get("/health")
async def health():
    return {"status": "ok"}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _serialise_plan(plan) -> dict:
    return {
        "plan_id": plan.plan_id,
        "original_message": plan.original_message,
        "reasoning": plan.reasoning,
        "steps": [
            {"id": s.id, "description": s.description, "tool": s.tool, "args": s.args}
            for s in plan.steps
        ],
        "summary": plan.summary,
    }


def _plan_response(plan: dict) -> RunResponse:
    return RunResponse(
        type="plan",
        plan_id=plan["plan_id"],
        reasoning=plan["reasoning"],
        steps=[PlanStep(**s) for s in plan["steps"]],
        summary=plan["summary"],
    )
