"""EnterPlanMode outside a conversation's turn: an unattended run and plan mode already on."""

from __future__ import annotations

import asyncio

from coscribe.conversation.plan_mode_entry import build_plan_mode_entry_tools
from coscribe.runtime import get_tool_metadata


def _tool(mode: str, unattended: bool) -> tuple[object, list[str]]:
    switched: list[str] = []

    async def switch() -> None:
        switched.append("plan")

    (tool,) = build_plan_mode_entry_tools(lambda: mode, switch, lambda: unattended)
    return tool, switched


def test_an_unattended_run_does_the_work_instead_of_waiting_for_an_approval() -> None:
    tool, switched = _tool("auto", unattended=True)
    assert asyncio.run(tool()).startswith("No one is here to approve a plan")  # type: ignore[operator]
    assert switched == []


def test_it_switches_once_and_says_so_when_already_on() -> None:
    tool, switched = _tool("manual", unattended=False)
    assert asyncio.run(tool()).startswith("Plan mode is on. Reading")  # type: ignore[operator]
    tool, switched_again = _tool("plan", unattended=False)
    assert asyncio.run(tool()).startswith("Plan mode is already on.")  # type: ignore[operator]
    assert (switched, switched_again) == (["plan"], [])
    assert tool.__name__ == "EnterPlanMode"  # type: ignore[attr-defined]
    metadata = get_tool_metadata(tool)  # type: ignore[arg-type]
    assert (metadata.risk_category, metadata.category) == ("READ", "tasks")
