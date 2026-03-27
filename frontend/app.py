"""
HITL Demo — Chainlit thin client.

Action buttons require an active AskActionMessage waiting state to render
in the Chainlit 2.x UI (confirmed from the frontend JS bundle). Regular
cl.Message(actions=[...]) sends actions to state but never renders them.

AskActionMessage + payload= (Chainlit 2.x API) is the correct pattern.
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


# ── Chainlit handlers ─────────────────────────────────────────────────────────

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

        # ── HITL loop: keep asking until the user proceeds or cancels ─────────
        while response["type"] == "plan":
            await cl.Message(content=_plan_markdown(response)).send()

            action_res = await cl.AskActionMessage(
                content="How would you like to proceed?",
                actions=[
                    cl.Action(name="proceed", payload={"value": "proceed"}, label="✅  Proceed"),
                    cl.Action(name="tweak",   payload={"value": "tweak"},   label="✏️   Tweak"),
                    cl.Action(name="cancel",  payload={"value": "cancel"},  label="❌  Cancel"),
                ],
                timeout=120,
            ).send()

            if action_res is None:
                await cl.Message(content="No response received — plan timed out.").send()
                return

            choice = action_res["payload"]["value"]

            if choice == "tweak":
                tweak_res = await cl.AskUserMessage(
                    content="Describe what you'd like to change in the plan:",
                    timeout=120,
                ).send()
                if tweak_res is None:
                    await cl.Message(content="No instruction received — cancelling.").send()
                    return
                next_msg = f"tweak: {tweak_res['output']}"
            else:
                next_msg = choice   # "proceed" or "cancel"

            async with cl.Step(name="Agent thinking", type="run") as step:
                step.input = next_msg
                response = await call_backend(next_msg, session_id)
                step.output = response.get("type", "")

        # ── Terminal response ─────────────────────────────────────────────────
        icons = {"result": "✅", "answer": "💬", "cancelled": "🚫"}
        icon = icons.get(response["type"], "")
        await cl.Message(content=f"{icon} {response['message']}").send()

    except RuntimeError as e:
        await cl.Message(content=f"⚠️ {e}").send()
