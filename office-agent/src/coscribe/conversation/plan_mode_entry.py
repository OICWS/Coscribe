"""EnterPlanMode: the model turns plan mode on itself before a large or unclear task, so its
research can change nothing until the person approves the plan (ExitPlanMode). It only takes
permissions away, so it asks no one; the person sees the mode pill change and can turn it off."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from ..runtime import tool_metadata

_PLAN_RULES = (
    "Reading, searching and task tracking run; anything that changes a file, runs code or acts "
    "outside this computer is refused. Research, record the steps with TaskCreate, then call "
    "ExitPlanMode(plan): the user's approval ends plan mode."
)


def build_plan_mode_entry_tools(
    mode: Callable[[], str], switch: Callable[[], Awaitable[None]], unattended: Callable[[], bool]
) -> list[Callable[..., Any]]:
    async def enter_plan_mode() -> str:
        """Turn plan mode on before a task that is large (many steps, many files changed, hard
        to undo) or unclear, so you research and plan before changing anything, and the user
        approves the plan before it runs. Also when the user asks you to plan first. Not for a
        small task: just do it."""
        if unattended():
            return "No one is here to approve a plan in this unattended run: do the work."
        if mode() == "plan":
            return f"Plan mode is already on. {_PLAN_RULES}"
        await switch()
        return f"Plan mode is on. {_PLAN_RULES}"

    return [
        tool_metadata(enter_plan_mode, name="EnterPlanMode", risk_category="READ", category="tasks")
    ]
