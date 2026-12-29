"""Small helpers of a conversation's turns: reply and title text, the usage event, the design
system a Slides conversation starts with, the note that a question card is still open, and the
mode pill's state with the note each mode puts in front of a turn, and what a failed turn shows."""

from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
from collections.abc import Sequence
from typing import Any, Protocol, cast

import httpx
import httpx2
import openai

from ..config import Settings
from ..runtime_lg import (
    MODE_NOTES,
    chat_turn,
    extract_text,
    is_steer,
    strip_mode_note,
    unwrap_use_tool_call,
)
from ..tool_titles import current_tool_name
from ..tools import DesignSystemStore, WorkspaceScope
from .events import EventSink
from .open_file import still_open
from .wire import AgentMessageEvent, ErrorEvent

logger = logging.getLogger(__name__)


class _Starting(Protocol):
    """What a conversation offers its first message: where it keeps state and its workspace."""

    settings: Any
    thread_id: str

    def workspace_scope(self) -> WorkspaceScope: ...

    def history_scope(self) -> WorkspaceScope | None: ...


async def reject_stale_file(
    session: _Starting, expected: dict[str, str], socket: EventSink
) -> bool:
    try:
        stale_open_file = not await asyncio.to_thread(
            still_open, session.workspace_scope(), session.history_scope(), expected
        )
    except asyncio.CancelledError:
        # A Stop during the digest has no new checkpoint or streamed text to keep.
        unrecorded = AgentMessageEvent(type="agent_message", text="[stopped]", unrecorded=True)
        await socket.send_json(unrecorded)
        await socket.send_json({"type": "tasks_changed"})
        raise
    if stale_open_file:
        await socket.send_json(
            ErrorEvent(
                type="error",
                stale_open_file=stale_open_file,
                message="The open file is stale or unavailable. Reopen it to retry.",
            )
        )
    return stale_open_file


def design_system_for_start(
    session: _Starting, artifact: str | None, system_id: str | None
) -> dict[str, Any] | None:
    """The library system a Slides or Design conversation's first message names, kept as a copy
    for the conversation (its deck begins as that copy, whatever happens to the library later),
    its pictures copied into the workspace for the conversation to use. None for any other start,
    and for a system that is no longer in the library."""
    if artifact not in ("slides", "design") or not system_id:
        return None
    store = DesignSystemStore(session.settings.state_dir)
    system = store.choose_for_thread(session.thread_id, system_id)
    if system is not None and system.get("assets"):
        workspace = session.workspace_scope().root
        system = {**system, "assets": store.copy_assets(system_id, workspace)}
    return system


def format_reply(text: str) -> str:
    if not text.strip():
        return "[no reply -- the model ended its turn without responding; try rephrasing]"
    return text


def build_instructions(agent_instructions: str | None, *, defer_tools: bool) -> str:
    """Appends _SEARCH_TOOLS_NOTE (only when some tools are actually left
    for ToolSearch to find) to whatever build_coordinator_agent
    assembled. Called where the agent is built and where its context is
    measured, from the same _tool_binding answer, so the note and the
    tool can't disagree."""
    notes: list[str] = []
    if defer_tools:
        notes.append(_SEARCH_TOOLS_NOTE)
    if not agent_instructions:
        return "\n\n".join(notes)
    return "\n\n".join([agent_instructions, *notes])


def usage_after_compaction(
    usage: chat_turn.UsageMetadata | None, tokens_saved: int
) -> chat_turn.UsageMetadata | None:
    """The last reported usage once a compaction took `tokens_saved` out of the context: an
    estimate, marked as one, until the next call reports its own. Its cache figures are gone,
    because the prefix they were about is."""
    if usage is None:
        return None
    total = max(1, usage["total_tokens"] - max(0, tokens_saved))
    estimate = {"input_tokens": total, "output_tokens": 0, "total_tokens": total, "estimated": True}
    return cast(chat_turn.UsageMetadata, estimate)


def usage_is_estimated(usage: chat_turn.UsageMetadata) -> bool:
    return bool(cast(dict[str, Any], usage).get("estimated"))


def usage_event(usage: chat_turn.UsageMetadata) -> dict[str, Any]:
    """Build the "usage" WS event from a response's chat_turn.UsageMetadata,
    including prompt-cache stats when the provider reports them --
    real, user-reported gap: the token counter only ever showed
    total_tokens, with no way to tell whether prompt caching was
    actually reducing anything or a long, tool-heavy conversation was
    genuinely just that large. `input_token_details.cache_read` is
    langchain-core's own standard field for "how many of this call's
    input tokens were served from cache" -- populated for Anthropic
    (this project's own explicit cache_control breakpoints) *and*,
    unprompted by any coscribe code, for any OpenAI-compatible provider
    too (langchain_openai maps the raw API's own `prompt_tokens_details.
    cached_tokens` into this same field -- confirmed by reading its
    source directly). GLM specifically documents "implicit caching":
    automatic, no cache_control equivalent needed, so this field simply
    starts appearing once a call's prompt prefix repeats one already
    seen. Omitted (not sent as 0) when the provider didn't report it at
    all, so the frontend can distinguish "no cache activity reported"
    from "genuinely zero tokens were cached this call" -- the two read
    very differently to a user trying to tell whether caching is
    working at all. cache_hit_rate is computed here, not on the
    frontend, so every caller (there are three) gets the identical
    definition (cache_read / input_tokens, Codex CLI's own metric,
    chosen over total_tokens as the denominator since output tokens are
    never cacheable and would understate the real hit rate)."""
    event: dict[str, Any] = {"type": "usage", "total_tokens": usage["total_tokens"]}
    if usage_is_estimated(usage):
        event["total_is_estimated"] = True
    cache_read = usage.get("input_token_details", {}).get("cache_read")
    input_tokens = usage.get("input_tokens")
    if cache_read is not None and input_tokens:
        event["cache_read_tokens"] = cache_read
        event["input_tokens"] = input_tokens
        event["cache_hit_rate"] = cache_read / input_tokens
    return event


# Only appended when Settings.defer_tools is on (see build_instructions
# below) -- the model has no other way to learn ToolSearch exists or
# when to reach for it, since most tools are hidden from its own tool
# list by default in that mode (see runtime_lg/tool_deferral.py).
_SEARCH_TOOLS_NOTE = (
    "Most tools beyond the basics aren't in your tool list -- this keeps "
    "this conversation's context small. If what you need isn't there (a "
    "PPTX/XLSX edit tool, a background script, a scheduled-task tool, "
    'etc.), call ToolSearch(query) first -- e.g. ToolSearch("pptx '
    'chart") -- it returns each match with its parameters. Run one with '
    "UseTool(name, arguments). Don't assume something can't be done "
    "just because you don't see a tool for it; search before giving up "
    "or falling back to a workaround. If the work needs a service no tool "
    "reaches (Notion, Jira, a CRM), call FindConnector and offer what it "
    "finds with OfferConnector rather than asking the user to set it up."
)


TITLE_INSTRUCTIONS = (
    "Name this conversation for a sidebar: at most 6 words (or 14 characters "
    "in Chinese or Japanese), in the language the user wrote in, saying what "
    "the user wants to accomplish. Omit your own actions and status. "
    "Reply with the title only -- no quotes, no ending punctuation."
)


# Characters of room in a sidebar row, counting a wide (Chinese, Japanese, Korean) one as two.
_TITLE_WIDTH = 40
# Limit work before stripping markup, including on unbounded model replies.
_TITLE_INPUT_LIMIT = 4096


# Some models (DeepSeek among them) sometimes answer the title request with reasoning or a
# tool call written out as text: a `<think>` block, a `<tool_call>` tag, or their own
# `<｜tool▁calls▁begin｜>` token, with the call's JSON after it. None of that is a title.
_REASONING = re.compile(r"<(think|thinking|reasoning)>.*?(</\1>|$)", re.IGNORECASE | re.DOTALL)
_TOOL_CALL = re.compile(
    r"<\s*(?:/\s*)?(tool_calls?|function_calls?|invoke)\b|<[|｜][^<>]*tool", re.IGNORECASE
)
_TAG = re.compile(r"<[|｜][^<>]*[|｜]>|</?[A-Za-z][\w:-]*/?>")


_NARRATION = re.compile(r"^I(?:['’]ll| will| can(?:['’]t|not| not))\b", re.IGNORECASE)


def title_for_goal(suggestion: str, goal: str) -> str:
    """Use a short user excerpt when the naming model answers the request itself."""
    title = clean_title(suggestion)
    return clean_title(goal) if _NARRATION.match(title) else title


def clean_title(text: str) -> str:
    """The model's reply as a sidebar title, or "" when it holds no title, so that the first message
    stays the label and the end of the first turn asks again."""
    text = _REASONING.sub("", text[:_TITLE_INPUT_LIMIT])
    call = _TOOL_CALL.search(text)
    if call:
        text = text[: call.start()]
    lines = [line for line in (_TAG.sub("", line).strip() for line in text.splitlines()) if line]
    title = " ".join(lines[0].split()) if lines else ""
    title = title.strip("\"'“”「」《》*#。.").strip()
    if title.startswith(("{", "[")):
        return ""
    return _fit_title(title)


def _fit_title(title: str) -> str:
    """The title cut to the sidebar's width, for a model that answers with a sentence
    although it was asked for a few words."""
    width = 0
    end = 0
    for char in title:
        width += 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        if width > _TITLE_WIDTH:
            break
        end += 1
    if end == len(title):
        return title
    cut = title[:end]
    space = cut.rfind(" ")
    return (cut[:space] if space > len(cut) * 0.6 else cut).rstrip() + "…"


# Whether the conversation has a question card still waiting, and the note that tells the model
# so on the person's next message (decision 0060).
#
# AskUserQuestion doesn't wait for its answer: the card stays in the conversation and the person
# answers whenever they like. A click arrives as a message starting with QUESTION_ANSWER_PREFIX;
# words of their own arrive as an ordinary message, and only the model can tell whether those
# words answer the card, so it is told the card is open and records an answer with
# AnswerQuestion. A card is open from its call until either of those, and a newer card
# replaces it. The page draws a click's message as the answered card, not as a bubble
# (frontend/src/lib/questionCards.ts).
QUESTION_ANSWER_PREFIX = "[Answers to your question card]"
ASK_TOOL = "AskUserQuestion"
ANSWER_TOOL = "AnswerQuestion"
# How AskUserQuestion's result starts; a conversation from before cards stopped waiting has the
# person's answer there instead, and that card is answered.
SHOWN_PREFIX = "The questions are on a card"

OPEN_QUESTION_NOTE = (
    "[Open question card]\n"
    "Your question card is still unanswered:\n{questions}\n"
    "If this message, with what they said before, settles every question, call "
    'AnswerQuestion first, before any other work. Leaving a question to you ("anything", '
    '"you decide", "随便") settles it: record the choice you make. If it settles only some, '
    "ask about the rest in a sentence of your reply, not with a new card: this card closes, "
    "with every answer, once their later words settle the rest. If it is about something else, "
    "leave the card open, don't ask again, and do what it asks.\n"
    "[/Open question card]\n"
)


def open_question(messages: Sequence[Any]) -> list[str]:
    """The questions of the card still waiting for an answer, or [] when none is. A call that
    failed drew no card and closed none, as on the page."""
    failed: set[str] = set()
    results: dict[str, str] = {}
    for message in reversed(messages):
        if getattr(message, "type", None) == "tool":
            if getattr(message, "status", "") == "error":
                failed.add(message.tool_call_id)
            results[message.tool_call_id] = extract_text(message.content)
        human = getattr(message, "type", None) == "human" and not is_steer(message)
        if human and is_question_answer(extract_text(message.content)):
            return []
        for call in reversed(getattr(message, "tool_calls", None) or []):
            if call.get("id") in failed:
                continue
            # A conversation saved before the rename (decision 0063) still holds the old ids.
            name, args = unwrap_use_tool_call(current_tool_name(call["name"]), call.get("args", {}))
            if current_tool_name(name) == ANSWER_TOOL:
                return []
            if current_tool_name(name) == ASK_TOOL:
                questions = args.get("questions")
                shown = results.get(call.get("id", ""), "").startswith(SHOWN_PREFIX)
                if not shown or not isinstance(questions, list):
                    return []
                return [str(q.get("question", "")) for q in questions if isinstance(q, dict)]
    return []


# Notes about the app (edits to a deck, a Doc or a design) can come before a click's message.
_ANSWER_RE = re.compile(r"^" + re.escape(QUESTION_ANSWER_PREFIX), re.MULTILINE)


def is_question_answer(text: str) -> bool:
    return _ANSWER_RE.search(strip_mode_note(text)) is not None


def open_question_note(messages: Sequence[Any], text: str) -> str:
    """The note for the person's new message `text`: empty unless a card is open and the message
    isn't a click on it."""
    if text.startswith(QUESTION_ANSWER_PREFIX):
        return ""
    questions = open_question(messages)
    if not questions:
        return ""
    return OPEN_QUESTION_NOTE.format(questions="\n".join(f"- {q}" for q in questions))


class PermissionModes:
    """The mode pill's state for one conversation, and what Auto mode and the cards' "allow
    similar" remember while it lasts (decision 0062)."""

    settings: Settings

    def _init_modes(self) -> None:
        self.plan_mode = False
        self.accept_edits = False
        # Auto mode: a reviewer model decides risky calls in the user's
        # place. After 3 blocks in a row or 20 in all it pauses and the
        # user is asked, as in Claude Code; the user approving one resumes it.
        self.auto_mode = False
        # Bypass mode approves every gated call, only while Settings allows it.
        self.bypass_mode = False
        self._auto_blocks_in_row = 0
        self._auto_blocks_total = 0
        self._auto_paused = False
        # What the person allowed on a card for the rest of the conversation, and the cards
        # answered that way whose call is still to be keyed (approval_scope.similar_call).
        self._similar_allowances: set[str] = set()
        self._similar_requests: set[str] = set()

    @property
    def permission_mode(self) -> str:
        """The mode pill's name for the mode in force."""
        if self.plan_mode:
            return "plan"
        if self.accept_edits:
            return "accept-edits"
        if self.auto_mode:
            return "auto"
        return "bypass" if self.bypass_mode else "manual"

    @property
    def mode_note(self) -> str:
        """The note in front of a turn's message that says how risky tool calls are handled."""
        return MODE_NOTES[self.permission_mode]

    def _toggle_mode(self, mode: str) -> None:
        """One mode at a time; toggling the current one returns to Manual. Bypass needs
        Settings' consent to come on."""
        if mode == "bypass" and not self.bypass_mode and not self.settings.allow_bypass_mode:
            return
        turning_on = mode != self.permission_mode
        self.plan_mode = turning_on and mode == "plan"
        self.accept_edits = turning_on and mode == "accept-edits"
        self.auto_mode = turning_on and mode == "auto"
        self.bypass_mode = turning_on and mode == "bypass"
        if self.auto_mode:
            self._auto_blocks_in_row = 0
            self._auto_paused = False


# A request that timed out, or a connection dropped once it was up: sending again can work.
# A refused connect, a proxy or a malformed request stays visible: only a setting fixes it.
_DROPPED = (
    TimeoutError,
    httpx.TimeoutException,
    httpx.ReadError,
    httpx.WriteError,
    httpx.CloseError,
    httpx.RemoteProtocolError,
    httpx2.TimeoutException,
    httpx2.ReadError,
    httpx2.WriteError,
    httpx2.CloseError,
    httpx2.RemoteProtocolError,
)


def turn_error_text(exc: BaseException) -> str:
    """What the chat shows for a turn that failed with `exc`; "" shows nothing. A model that
    times out or drops its connection isn't the person's mistake, and the library's message
    (constructor arguments, environment variables) is advice for developers: the turn just
    ends and sending again starts a new request. The provider SDKs already retried the request
    before it opened; a stream cut later isn't retried, since its first part is on screen."""
    seen: BaseException | None = exc
    while seen is not None:
        if isinstance(seen, _DROPPED):
            return ""
        # The openai SDK wraps the transport error it gave up on; look at what it wrapped.
        if not isinstance(seen, openai.APIConnectionError):
            break
        if isinstance(seen, openai.APITimeoutError):
            return ""
        seen = seen.__cause__
    return str(exc)


def failed_turn_event(exc: BaseException) -> ErrorEvent:
    """The event that ends a turn that failed with `exc`. The chat may show nothing for it, so
    the log keeps the whole error."""
    logger.warning("Turn failed: %s", exc, exc_info=exc)
    if isinstance(
        exc,
        (
            chat_turn.ModelReplyInterrupted,
            chat_turn.ModelReplyIncomplete,
            chat_turn.ToolResultUncertain,
        ),
    ):
        return ErrorEvent(type="error", message=str(exc), reply_failure=exc.reply_failure)
    return ErrorEvent(type="error", message=turn_error_text(exc))
