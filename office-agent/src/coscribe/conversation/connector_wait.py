"""`WaitForMcpServers`: a conversation that starts while the app is still connecting its
connectors waits for them, rather than telling the person a service is out of reach. The tools
an agent has are fixed for the turn it runs (they are provider-cached, decision 0001), so a
connector that connects during the wait reaches it in a turn of its own right after this one,
like an offered connector the person connects (`connected_note`)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any

from ..runtime import tool_metadata
from .connector_offer import CONNECTED_NOTE_PREFIX, ConnectorDirectory

_POLL_SECONDS = 0.25
_LONGEST_WAIT = 120


def ready_note(titles: list[str]) -> str:
    """The turn that follows a wait in which connectors finished connecting."""
    return (
        f"{CONNECTED_NOTE_PREFIX} {' and '.join(titles)} finished connecting. Their tools are "
        "available now: find them with ToolSearch and carry on with what the user asked for."
    )


def build_connector_wait_tools(
    directory: ConnectorDirectory,
    tell: Callable[[str, str], object],
    is_workflow_run: Callable[[], bool],
    poll: float = _POLL_SECONDS,
    clock: Callable[[], float] = time.monotonic,
) -> list[Callable[..., Any]]:
    async def wait_for_mcp_servers(timeout_seconds: int = 30) -> dict[str, Any]:
        """Wait for connectors that are still connecting, such as just after the app started.
        Call it when the user's request needs a service you have no tool for and a connector
        for it may still be connecting; FindConnector shows whether one is set up. Returns
        "ready" (finished connecting), "failed" (gave up; the user can see why in Settings >
        Connectors) and "still_connecting". The tools of a ready connector come in a new
        message right after this turn: say in one sentence that you'll carry on once they
        are loaded and end your turn.

        Args:
            timeout_seconds: how long to wait at most, 1 to 120.
        """
        waiting = set(directory.connecting())
        if not waiting:
            return {
                "ready": [],
                "failed": [],
                "still_connecting": [],
                "note": "No connector is connecting: the tools you can find now are all there "
                "are. FindConnector suggests one that isn't set up.",
            }
        deadline = clock() + max(1, min(timeout_seconds, _LONGEST_WAIT))
        pending = waiting
        while pending and clock() < deadline:
            await asyncio.sleep(poll)
            pending = set(directory.connecting()) & waiting
        connected = set(directory.connected())
        ready = sorted((waiting - pending) & connected)
        failed = sorted(waiting - pending - connected)
        if ready and is_workflow_run():
            note = "This run can't load new tools: carry on without them."
        elif ready:
            tell("connectors:ready", ready_note([directory.title(n) for n in ready]))
            note = "Their tools come in a new message right after this turn: end your turn now."
        else:
            note = "Nothing new to use: carry on with the tools you have."
        return {
            "ready": [directory.title(n) for n in ready],
            "failed": [directory.title(n) for n in failed],
            "still_connecting": [directory.title(n) for n in sorted(pending)],
            "note": note,
        }

    return [
        tool_metadata(
            wait_for_mcp_servers,
            name="WaitForMcpServers",
            risk_category="READ",
            category="connectors",
        )
    ]
