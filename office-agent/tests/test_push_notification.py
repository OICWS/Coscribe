"""PushNotification: the message it hands the server, and when it sends nothing."""

from __future__ import annotations

from typing import Any

import pytest

from coscribe.conversation.push_notification import build_push_notification_tools
from coscribe.runtime import get_tool_metadata


def _tool(listening: bool = True) -> tuple[Any, list[tuple[str, str]], list[float]]:
    sent: list[tuple[str, str]] = []
    now = [100.0]

    def send(thread_id: str, message: str) -> bool:
        sent.append((thread_id, message))
        return listening

    (tool,) = build_push_notification_tools(send, "t1", clock=lambda: now[0])
    return tool, sent, now


def test_it_sends_the_message_in_one_line_for_this_conversation() -> None:
    tool, sent, _ = _tool()
    assert tool(message="The deck is ready:\n 14 slides,   checked.") == {"sent": True}
    assert sent == [("t1", "The deck is ready: 14 slides, checked.")]
    assert tool.__name__ == "PushNotification"
    assert get_tool_metadata(tool).risk_category == "READ"


def test_a_second_within_a_minute_is_held_back_and_one_after_goes() -> None:
    tool, sent, now = _tool()
    tool(message="first")
    now[0] += 59
    assert tool(message="second") == {
        "sent": False,
        "why": "a notification went out less than a minute ago",
    }
    now[0] += 1
    assert tool(message="third") == {"sent": True}
    assert [m for _, m in sent] == ["first", "third"]


def test_with_no_desktop_app_it_says_so_and_does_not_hold_the_next_one_back() -> None:
    tool, sent, _ = _tool(listening=False)
    assert tool(message="done") == {"sent": False, "why": "no desktop app is open to show it"}
    assert tool(message="done again") == {
        "sent": False,
        "why": "no desktop app is open to show it",
    }
    assert len(sent) == 2


@pytest.mark.parametrize(
    ("message", "error"),
    [(" \n ", "Write the message"), ("x" * 181, "Keep the message to 180 characters; it is 181")],
)
def test_an_empty_or_long_message_is_refused(message: str, error: str) -> None:
    tool, sent, _ = _tool()
    with pytest.raises(ValueError, match=error):
        tool(message=message)
    assert sent == []
    assert tool(message="x" * 180) == {"sent": True}
