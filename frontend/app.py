"""
HITL Demo — Chainlit thin client.

Action buttons require an active AskActionMessage waiting state to render
in the Chainlit 2.x UI (confirmed from the frontend JS bundle). Regular
cl.Message(actions=[...]) sends actions to state but never renders them.

AskActionMessage + payload= (Chainlit 2.x API) is the correct pattern.

Resumption:
  The Chainlit thread_id is used as the backend session_id so the two are
  always in sync.  @cl.on_chat_resume checks the backend state and
  re-presents the HITL prompt if the session is still in awaiting_approval.
  This requires Chainlit data persistence (LITERAL_API_KEY or a custom data
  layer) so that thread IDs survive browser refreshes.
"""
from __future__ import annotations

import os

import chainlit as cl
from chainlit.element import TaskStatus
import httpx

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
_TIMEOUT = httpx.Timeout(60.0)


# ── Backend calls ──────────────────────────────────────────────────────────────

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


async def get_backend_session(session_id: str) -> dict | None:
    """Return the raw session state dict from the backend, or None on error."""
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        try:
            resp = await client.get(f"{BACKEND_URL}/api/session/{session_id}")
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError:
            return None


# ── Rendering ─────────────────────────────────────────────────────────────────

def _plan_markdown(response: dict) -> str:
    steps = "\n".join(
        f"  {i + 1}. **{s['description']}** `{s['tool']}`"
        for i, s in enumerate(response.get("steps", []))
    )
    return f"### Proposed Plan\n\n{steps}\n\n**Summary:** {response['summary']}"


# ── Ask helpers ───────────────────────────────────────────────────────────────

async def ask_helper(func, **kwargs):
    """Call an Ask* constructor and retry until a non-None response is received."""
    res = await func(**kwargs).send()
    while not res:
        res = await func(**kwargs).send()
    return res


# ── Task list helpers ─────────────────────────────────────────────────────────

async def _build_task_list(task_list: cl.TaskList, steps: list, status: str) -> None:
    """Rebuild task_list in-place from plan steps and push the update."""
    task_list.tasks = []
    task_list.status = status
    for step in steps:
        await task_list.add_task(
            cl.Task(
                title=f"{step['description']} ({step['tool']})",
                status=TaskStatus.READY,
            )
        )
    await task_list.send()


async def _set_all_task_status(task_list: cl.TaskList, status: TaskStatus, label: str) -> None:
    for task in task_list.tasks:
        task.status = status
    task_list.status = label
    await task_list.send()


# ── HITL loop (shared between on_message and on_chat_resume) ──────────────────

async def _run_hitl(response: dict, session_id: str) -> None:
    """Drive the plan→approval loop then render the terminal response."""
    task_list = cl.TaskList()

    try:
        while response["type"] == "plan":
            await _build_task_list(task_list, response.get("steps", []), "Awaiting approval")
            await cl.Message(content=_plan_markdown(response)).send()

            action_res = await ask_helper(
                cl.AskActionMessage,
                content="How would you like to proceed?",
                actions=[
                    cl.Action(name="proceed", payload={"value": "proceed"}, label="✅  Proceed"),
                    cl.Action(name="tweak",   payload={"value": "tweak"},   label="✏️   Tweak"),
                    cl.Action(name="cancel",  payload={"value": "cancel"},  label="❌  Cancel"),
                ],
                timeout=120,
            )

            choice = action_res.get("payload", {}).get("value")

            if choice == "tweak":
                tweak_res = await ask_helper(
                    cl.AskUserMessage,
                    content="Describe what you'd like to change in the plan:",
                    timeout=120,
                )
                next_msg = f"tweak: {tweak_res['output']}"
            else:
                next_msg = choice  # "proceed" or "cancel"

            if choice == "proceed":
                await _set_all_task_status(task_list, TaskStatus.RUNNING, "Running")

            async with cl.Step(name="Agent thinking", type="run") as step:
                step.input = next_msg
                response = await call_backend(next_msg, session_id)
                step.output = response.get("type", "")

            if choice == "proceed" and response["type"] == "result":
                await _set_all_task_status(task_list, TaskStatus.DONE, "Done")

        icons = {"result": "✅", "answer": "💬", "cancelled": "🚫"}
        icon = icons.get(response["type"], "")
        await cl.Message(content=f"{icon} {response['message']}").send()

    except RuntimeError as e:
        await cl.Message(content=f"⚠️ {e}").send()


# ── Chainlit handlers ─────────────────────────────────────────────────────────

@cl.on_chat_start
async def on_chat_start():
    session_id = cl.context.session.thread_id
    cl.user_session.set("session_id", session_id)
    await cl.Message(
        content=(
            "Hello! Describe a task and I'll reason through it, "
            "propose a plan for your approval, then execute it.\n\n"
            "After execution you can ask follow-up questions or give me a new task."
        )
    ).send()


@cl.on_chat_resume
async def on_chat_resume(thread):
    """Reconnect to an existing backend session after a browser disconnect."""
    session_id = thread["id"]
    cl.user_session.set("session_id", session_id)

    state = await get_backend_session(session_id)
    if state is None:
        return

    if state["phase"] == "awaiting_approval" and state.get("plan"):
        await cl.Message(content="Welcome back! Resuming your pending approval.").send()
        plan = state["plan"]
        response = {
            "type": "plan",
            "plan_id": plan.get("plan_id"),
            "steps": plan.get("steps", []),
            "summary": plan.get("summary", ""),
            "reasoning": plan.get("reasoning", ""),
        }
        await _run_hitl(response, session_id)


@cl.on_message
async def on_message(message: cl.Message):
    session_id = cl.user_session.get("session_id")
    try:
        async with cl.Step(name="Agent thinking", type="run") as step:
            step.input = message.content
            response = await call_backend(message.content, session_id)
            step.output = response.get("type", "")

        await _run_hitl(response, session_id)

    except RuntimeError as e:
        await cl.Message(content=f"⚠️ {e}").send()
