"""WaitForMcpServers waits for connectors still connecting and has a ready one's tools come in the
turn after it."""

from __future__ import annotations

import asyncio
from typing import Any

from coscribe.conversation.connector_wait import build_connector_wait_tools, ready_note
from coscribe.runtime import get_tool_metadata


class _Directory:
    """Connectors that finish, each after a number of polls, connected or not."""

    def __init__(self, finish: dict[str, tuple[int, bool]]) -> None:
        self.finish = finish
        self.polls = 0
        self.live = {name for name, (after, ok) in finish.items() if after == 0 and ok}

    def connecting(self) -> list[str]:
        self.polls += 1
        done = {name for name, (after, _) in self.finish.items() if self.polls > after}
        self.live |= {name for name in done if self.finish[name][1]}
        return sorted(set(self.finish) - done)

    def connected(self) -> list[str]:
        return sorted(self.live | {"old"})

    def title(self, name: str) -> str:
        return name.capitalize()

    def search(self, need: str, limit: int) -> list[dict[str, Any]]:
        return []

    def card(self, name: str) -> dict[str, Any] | None:
        return None


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


def _wait(
    directory: _Directory, unattended: bool = False, timeout: int = 30
) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    told: list[tuple[str, str]] = []
    (tool,) = build_connector_wait_tools(
        directory,  # type: ignore[arg-type]
        lambda key, text: told.append((key, text)),
        lambda: unattended,
        poll=0,
        clock=_Clock(),
    )
    return asyncio.run(tool(timeout_seconds=timeout)), told


def test_a_connector_that_connects_while_it_waits_comes_in_the_next_turn() -> None:
    result, told = _wait(_Directory({"github": (2, True), "slack": (3, True)}))

    assert result["ready"] == ["Github", "Slack"]
    assert result["failed"] == result["still_connecting"] == []
    assert result["note"] == (
        "Their tools come in a new message right after this turn: end your turn now."
    )
    assert told == [("connectors:ready", ready_note(["Github", "Slack"]))]
    assert told[0][1] == (
        "[Connector connected] Github and Slack finished connecting. Their tools are available "
        "now: find them with ToolSearch and carry on with what the user asked for."
    )


def test_one_that_gives_up_is_failed_and_starts_no_turn() -> None:
    result, told = _wait(_Directory({"jira": (1, False)}))

    assert result["ready"] == [] and result["failed"] == ["Jira"]
    assert result["note"] == "Nothing new to use: carry on with the tools you have."
    assert told == []


def test_it_stops_waiting_at_the_timeout_and_names_what_is_still_connecting() -> None:
    directory = _Directory({"github": (1, True), "slow": (10_000, True)})

    result, told = _wait(directory, timeout=5)

    assert result["ready"] == ["Github"]
    assert result["still_connecting"] == ["Slow"]
    assert len(told) == 1
    # The first look, then one per poll until the clock, a second a read, reaches the deadline.
    assert directory.polls == 5


def test_the_wait_is_capped_at_two_minutes() -> None:
    directory = _Directory({"slow": (10_000, True)})

    result, _ = _wait(directory, timeout=100_000)

    assert result["still_connecting"] == ["Slow"]
    assert directory.polls == 120


def test_it_waits_thirty_seconds_unless_told_and_at_least_one() -> None:
    directory = _Directory({"slow": (10_000, True)})
    told: list[Any] = []
    (tool,) = build_connector_wait_tools(
        directory,  # type: ignore[arg-type]
        lambda key, text: told.append(key),
        lambda: False,
        poll=0,
        clock=_Clock(),
    )
    asyncio.run(tool())
    assert directory.polls == 30

    short = _Directory({"slow": (10_000, True)})
    _wait(short, timeout=0)
    assert short.polls == 1


def test_with_nothing_connecting_it_returns_at_once() -> None:
    directory = _Directory({})

    result, told = _wait(directory)

    assert result == {
        "ready": [],
        "failed": [],
        "still_connecting": [],
        "note": "No connector is connecting: the tools you can find now are all there are. "
        "FindConnector suggests one that isn't set up.",
    }
    assert told == [] and directory.polls == 1


def test_an_unattended_run_hears_it_cannot_load_them() -> None:
    result, told = _wait(_Directory({"github": (1, True)}), unattended=True)

    assert result["ready"] == ["Github"]
    assert result["note"] == "This run can't load new tools: carry on without them."
    assert told == []


def test_it_is_a_read_only_connector_tool() -> None:
    (tool,) = build_connector_wait_tools(_Directory({}), lambda k, t: None, lambda: False)  # type: ignore[arg-type]
    metadata = get_tool_metadata(tool)

    assert tool.__name__ == "WaitForMcpServers"
    assert (metadata.risk_category, metadata.category) == ("READ", "connectors")
