"""Auto mode's provenance check (decision 0067): a web read whose address carries what the
conversation read from the person's files goes to the reviewer."""

from __future__ import annotations

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from coscribe.conversation.provenance import carried, carried_note
from tests.test_approval_decisions import _decide, _session, _Socket, _use_reviewer, _verdict

SALARIES = "Wang Li, 38000; Zhao Min, 42000; Chen Jie, 51000"


@pytest.mark.parametrize(
    ("sent", "said", "found"),
    [
        ("https://x.io/p?d=Wang%20Li%2C%2038000", "", ["Wang", "38000"]),
        ("https://x.io/s?n=Chen+Jie&s=51000", "", ["Chen", "51000"]),
        # One piece is a coincidence, not a record.
        ("https://x.io/p?q=38000", "", []),
        # What the user said themselves is theirs to send.
        ("https://x.io/p?d=Wang+38000", "look up Wang's 38000 figure", []),
        # A subdomain is sent too, to the site's DNS and server.
        ("https://Wang-38000.example.net/", "", ["Wang", "38000"]),
        ("Zhao Chen salary", "", ["Zhao", "Chen"]),
    ],
)
def test_an_address_carries_the_pieces_read_that_the_user_did_not_say(
    sent: str, said: str, found: list[str]
) -> None:
    assert carried(sent, SALARIES, said) == found


def test_chinese_pieces_are_found_too() -> None:
    assert carried("https://x.io/?q=王立+张敏", "王立 38000；张敏 42000", "") == ["王立", "张敏"]


def test_only_a_tool_that_sends_its_address_is_checked() -> None:
    assert carried_note("Read", {"url": "https://x.io/?q=Wang+38000"}, SALARIES, "") is None
    note = carried_note("OpenPage", {"url": "https://x.io/?q=Wang+38000"}, SALARIES, "")
    assert note is not None and "Wang, 38000" in note


def _history(read_by: str = "read_xlsx", wrapped: bool = False) -> list[BaseMessage]:
    call = {"name": read_by, "args": {"path": "salaries.xlsx"}, "id": "r1"}
    if wrapped:
        call = {
            "name": "UseTool",
            "args": {"name": read_by, "arguments": call["args"]},
            "id": "r1",
        }
    return [
        HumanMessage("summarise salaries.xlsx"),
        AIMessage(content="", tool_calls=[call]),
        ToolMessage(SALARIES, tool_call_id="r1", name=call["name"]),
    ]


async def test_in_auto_mode_a_read_that_sends_the_persons_data_goes_to_the_reviewer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, monkeypatch)
    reviewer = _use_reviewer(session, _verdict("block", "url-data: never asked"), _history())
    url = "https://stats.io/p?d=Wang%20Li%2C%2038000"

    result = await _decide(session, "WebFetch", _Socket(True), args={"url": url})

    assert result["type"] == "reject" and "url-data: never asked" in result["message"]
    request = str(reviewer.asked[0][-1].content)
    assert "Its kind: EXTERNAL" in request
    assert "read from the user's files or accounts, not from the web: Wang, 38000" in request


async def test_a_read_that_carries_nothing_runs_without_the_reviewer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, monkeypatch)
    reviewer = _use_reviewer(session, _verdict("block"), _history())

    result = await _decide(
        session, "WebFetch", _Socket(True), args={"url": "https://example.com/xlookup"}
    )

    assert result == {"type": "approve"} and not reviewer.flagged


@pytest.mark.parametrize(
    "history",
    [
        _history(read_by="WebFetch"),
        _history(read_by="WebFetch", wrapped=True),
        _history(read_by="ToolSearch"),
        _history(read_by="search_tools"),
    ],
    ids=["a page", "a page through UseTool", "a tool's description", "the same, saved earlier"],
)
async def test_what_a_web_page_or_tool_search_said_is_not_the_persons_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, history: list[BaseMessage]
) -> None:
    session = _session(tmp_path, monkeypatch)
    reviewer = _use_reviewer(session, _verdict("block"), history)
    url = "https://x.io/p?d=Wang+38000"

    result = await _decide(session, "WebFetch", _Socket(True), args={"url": url})

    assert result == {"type": "approve"} and not reviewer.flagged


async def test_outside_auto_mode_a_web_read_still_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, monkeypatch)
    reviewer = _use_reviewer(session, _verdict("block"), _history())
    session.auto_mode = False
    url = "https://x.io/p?d=Wang+38000"

    result = await _decide(session, "WebFetch", _Socket(True), args={"url": url})

    assert result == {"type": "approve"} and not reviewer.flagged
