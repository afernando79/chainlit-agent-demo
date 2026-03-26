"""
Session state storage.

Mock (default):  USE_MOCK_DB=true   — in-memory dict, no infrastructure needed.
Real Postgres:   USE_MOCK_DB=false  — set DATABASE_URL=postgresql://user:pass@host/db
                 and ensure this table exists:

    CREATE TABLE agent_sessions (
        session_id     TEXT PRIMARY KEY,
        phase          TEXT NOT NULL DEFAULT 'idle',
        plan           JSONB,
        history_digest TEXT,
        updated_at     TIMESTAMPTZ DEFAULT now()
    );

The interface (get_session / save_session) is identical in both modes —
swap the env var without touching any other code.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

USE_MOCK_DB: bool = os.getenv("USE_MOCK_DB", "true").lower() == "true"
DATABASE_URL: str | None = os.getenv("DATABASE_URL")

# ── In-memory store (mock only) ───────────────────────────────────────────────

_store: dict[str, dict[str, Any]] = {}


# ── Session model ─────────────────────────────────────────────────────────────

@dataclass
class SessionState:
    session_id: str
    phase: str = "idle"              # idle | awaiting_approval | executing | executed
    plan: dict[str, Any] = field(default_factory=dict)
    history_digest: str = ""         # compact summary written after execution


# ── Public interface ──────────────────────────────────────────────────────────

async def get_session(session_id: str) -> SessionState:
    if USE_MOCK_DB:
        data = _store.get(session_id, {})
        return SessionState(
            session_id=session_id,
            phase=data.get("phase", "idle"),
            plan=data.get("plan", {}),
            history_digest=data.get("history_digest", ""),
        )
    return await _pg_get(session_id)


async def save_session(state: SessionState) -> None:
    if USE_MOCK_DB:
        _store[state.session_id] = {
            "phase": state.phase,
            "plan": state.plan,
            "history_digest": state.history_digest,
        }
        return
    await _pg_save(state)


# ── Postgres implementation ───────────────────────────────────────────────────

async def _pg_get(session_id: str) -> SessionState:
    import asyncpg  # lazy import — only needed when USE_MOCK_DB=false
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        row = await conn.fetchrow(
            "SELECT phase, plan, history_digest FROM agent_sessions WHERE session_id = $1",
            session_id,
        )
        if row is None:
            return SessionState(session_id=session_id)
        return SessionState(
            session_id=session_id,
            phase=row["phase"],
            plan=json.loads(row["plan"]) if row["plan"] else {},
            history_digest=row["history_digest"] or "",
        )
    finally:
        await conn.close()


async def _pg_save(state: SessionState) -> None:
    import asyncpg  # lazy import — only needed when USE_MOCK_DB=false
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        await conn.execute(
            """
            INSERT INTO agent_sessions (session_id, phase, plan, history_digest, updated_at)
            VALUES ($1, $2, $3, $4, now())
            ON CONFLICT (session_id) DO UPDATE SET
                phase          = EXCLUDED.phase,
                plan           = EXCLUDED.plan,
                history_digest = EXCLUDED.history_digest,
                updated_at     = EXCLUDED.updated_at
            """,
            state.session_id,
            state.phase,
            json.dumps(state.plan),
            state.history_digest,
        )
    finally:
        await conn.close()
