"""Clearing old tool results from what the model is sent, before a conversation needs compacting.

Most of a long office conversation is tool output the model has already used: a document read
in full, a search's hits, a script's printout. LangChain's `ClearToolUsesEdit` replaces older
results with a placeholder, but it moves its boundary on every call (or, with
`clear_at_least`, clears one fixed amount and then nothing more), and a provider's prompt cache
is lost from the first message that changes. Here the boundary moves in steps of `STEP` tool
results, so the cached prefix is lost about once every `STEP` tool calls rather than on each.
Only the request is edited: the history keeps every result, so compaction and the transcript
still read them whole.
"""

from __future__ import annotations

from typing import Any

from langchain.agents.middleware import ContextEditingMiddleware
from langchain_core.messages import AnyMessage, ToolMessage

from ..runtime import standing_notes_in
from ..tool_titles import current_tool_name

KEEP = 6
STEP = 8
PLACEHOLDER = (
    "[This earlier tool result was cleared to save context. Call the tool again if you need it.]"
)
# Results the model can't get back by calling again, or that steer the rest of the work: the
# plan, the user's answers, a skill's instructions, a sub-agent's report, a found tool's schema.
KEPT_TOOLS = frozenset(
    {
        "TaskCreate",
        "TaskList",
        "TaskUpdate",
        "AskUserQuestion",
        "AnswerQuestion",
        "Remember",
        "Skill",
        "ReadSkillFile",
        "Agent",
        "BackgroundAgent",
        "ReviewWork",
        "ToolSearch",
    }
)


class ClearOldToolResults:
    """A `ContextEdit` (LangChain's protocol): edits the request's copy of the messages."""

    def __init__(self, trigger_tokens: int) -> None:
        self.trigger_tokens = trigger_tokens

    def apply(self, messages: list[AnyMessage], *, count_tokens: Any) -> None:
        if count_tokens(messages) <= self.trigger_tokens:
            return
        clearable = [
            i
            for i, m in enumerate(messages)
            if isinstance(m, ToolMessage) and current_tool_name(m.name or "") not in KEPT_TOOLS
        ]
        count = (max(0, len(clearable) - KEEP) // STEP) * STEP
        cleared = clearable[:count]
        # A standing note leaves with the result that carried it unless it is kept: on the last
        # cleared result that held it, when no message still in full holds it.
        gone = set(cleared)
        kept_texts = [message_text(m) for i, m in enumerate(messages) if i not in gone]
        still_shown = set(standing_notes_in(kept_texts))
        carrier: dict[str, int] = {}
        for i in cleared:
            for note in standing_notes_in([message_text(messages[i])]):
                if note not in still_shown:
                    carrier[note] = i
        for i in cleared:
            notes = [note.strip() for note, at in carrier.items() if at == i]
            content = "\n\n".join([PLACEHOLDER, *notes])
            messages[i] = messages[i].model_copy(update={"content": content, "artifact": None})


def message_text(message: AnyMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(
        part.get("text", "") if isinstance(part, dict) else str(part) for part in content
    )


def clear_old_tool_results_middleware(trigger_tokens: int) -> ContextEditingMiddleware:
    return ContextEditingMiddleware(edits=[ClearOldToolResults(trigger_tokens)])
