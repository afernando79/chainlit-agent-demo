"""
HITL Demo — Chainlit thin client.

Chainlit 2.x renders action buttons via cl.Message(actions=[...]) +
@cl.action_callback, not AskActionMessage. This keeps the HITL gate in
the UI while all phase logic remains in the backend.

Contract with the backend:
  send { message, session_id } → render based on response.type
"""
from __future__ import annotations

import os
import uuid

import chainlit as cl
import httpx

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
_TIMEOUT = httpx.Timeout(60.0)


# ── Backend call ──────────────────────────────────────────────────────────────

async def call_backend(message: str, session_id: str) -> dict:
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        try:
            resp = await client.post(
                f"{BACKEND_URL}/api/run",
                json={"message": message, "session_id": session_id},
            )
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPStatusError as e:
            detail = e.response.json().get("detail", str(e))
            raise RuntimeError(detail) from e


# ── Rendering ─────────────────────────────────────────────────────────────────

def _plan_markdown(response: dict) -> str:
    steps = "\n".join(
        f"  {i + 1}. **{s['description']}** `{s['tool']}`"
        for i, s in enumerate(response.get("steps", []))
    )
    return f"### Proposed Plan\n\n{steps}\n\n**Summary:** {response['summary']}"


async def _show_plan(response: dict):
    """Render the plan then attach HITL buttons on a separate message."""
    await cl.Message(content=_plan_markdown(response)).send()

    actions = [
        cl.Action(name="proceed", payload={"value": "proceed"}, label="✅  Proceed"),
        cl.Action(name="tweak",   payload={"value": "tweak"},   label="✏️   Tweak"),
        cl.Action(name="cancel",  payload={"value": "cancel"},  label="❌  Cancel"),
    ]
    action_msg = cl.Message(content="How would you like to proceed?", actions=actions)
    await action_msg.send()
    # Store so callbacks can remove buttons after a click
    cl.user_session.set("action_msg", action_msg)


async def _handle_response(response: dict):
    """Route a backend response to the appropriate renderer."""
    if response["type"] == "plan":
        await _show_plan(response)
    else:
        icons = {"result": "✅", "answer": "💬", "cancelled": "🚫"}
        icon = icons.get(response["type"], "")
        await cl.Message(content=f"{icon} {response['message']}").send()


# ── Chat lifecycle ────────────────────────────────────────────────────────────

@cl.on_chat_start
async def on_chat_start():
    cl.user_session.set("session_id", str(uuid.uuid4()))
    await cl.Message(
        content=(
            "Hello! Describe a task and I'll reason through it, "
            "propose a plan for your approval, then execute it.\n\n"
            "After execution you can ask follow-up questions or give me a new task."
        )
    ).send()


@cl.on_message
async def on_message(message: cl.Message):
    session_id = cl.user_session.get("session_id")
    try:
        async with cl.Step(name="Agent thinking", type="run") as step:
            step.input = message.content
            response = await call_backend(message.content, session_id)
            step.output = response.get("type", "")
        await _handle_response(response)
    except RuntimeError as e:
        await cl.Message(content=f"⚠️ {e}").send()


# ── HITL action callbacks ─────────────────────────────────────────────────────

async def _dismiss_buttons():
    action_msg: cl.Message | None = cl.user_session.get("action_msg")
    if action_msg:
        await action_msg.remove_actions()
        cl.user_session.set("action_msg", None)


@cl.action_callback("proceed")
async def on_proceed(action: cl.Action):
    await _dismiss_buttons()
    session_id = cl.user_session.get("session_id")
    try:
        async with cl.Step(name="Executing plan", type="run") as step:
            step.input = "proceed"
            response = await call_backend("proceed", session_id)
            step.output = response.get("type", "")
        await _handle_response(response)
    except RuntimeError as e:
        await cl.Message(content=f"⚠️ {e}").send()


@cl.action_callback("cancel")
async def on_cancel(action: cl.Action):
    await _dismiss_buttons()
    session_id = cl.user_session.get("session_id")
    try:
        response = await call_backend("cancel", session_id)
        await _handle_response(response)
    except RuntimeError as e:
        await cl.Message(content=f"⚠️ {e}").send()


@cl.action_callback("tweak")
async def on_tweak(action: cl.Action):
    await _dismiss_buttons()
    session_id = cl.user_session.get("session_id")
    try:
        tweak_res = await cl.AskUserMessage(
            content="Describe what you'd like to change in the plan:",
            timeout=120,
        ).send()

        if tweak_res is None:
            response = await call_backend("cancel", session_id)
        else:
            async with cl.Step(name="Revising plan", type="run") as step:
                step.input = tweak_res["output"]
                response = await call_backend(f"tweak: {tweak_res['output']}", session_id)
                step.output = response.get("type", "")

        await _handle_response(response)
    except RuntimeError as e:
        await cl.Message(content=f"⚠️ {e}").send()
