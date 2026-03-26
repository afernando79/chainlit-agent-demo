"""
Mock responder — handles follow-up messages after a plan has executed.
Decides: does this need a new plan, or can it be answered from context?

Replace the body of `run()` with a real ADK/LLM call that receives
history_digest + message and classifies: new_task | direct_answer.
"""
from __future__ import annotations

from dataclasses import dataclass

# Words that suggest the user wants a new action rather than a question
_NEW_TASK_SIGNALS = {
    "now", "also", "next", "another", "new", "different",
    "change", "instead", "update", "add", "remove", "redo",
}


@dataclass
class FollowUpResult:
    needs_plan: bool
    answer: str | None = None   # set when needs_plan=False


class ResponderAgent:
    async def run(self, message: str, history_digest: str) -> FollowUpResult:
        words = set(message.lower().split())
        if words & _NEW_TASK_SIGNALS:
            return FollowUpResult(needs_plan=True)

        return FollowUpResult(
            needs_plan=False,
            answer=(
                f"Based on what was completed — _{history_digest}_\n\n"
                f"To address your question: the outcome is consistent with expectations."
            ),
        )
