"""SQLite ownership and graph operations for the CLI and web hosts."""

import asyncio
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.config import get_config
from langgraph.constants import TAG_NOSTREAM
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import get_runtime
from langgraph.types import Command, interrupt

from ..workflows import WorkflowRun


def open_checkpointer(path: Path) -> AbstractAsyncContextManager[AsyncSqliteSaver]:
    return AsyncSqliteSaver.from_conn_string(str(path))


_PAGE = 50
_SQL_VARIABLES = 500


def _message_ids(saver: AsyncSqliteSaver, type_: str, blob: bytes) -> frozenset[str] | None:
    """None when this checkpoint can't be proved redundant, so it is kept."""
    checkpoint = saver.serde.loads_typed((type_, blob))
    messages = checkpoint.get("channel_values", {}).get("messages")
    if not isinstance(messages, list):
        return None
    ids = [getattr(m, "id", None) for m in messages]
    if not all(isinstance(i, str) for i in ids):
        return None
    return frozenset(ids)  # type: ignore[arg-type]


def _decode_page(
    saver: AsyncSqliteSaver, rows: list[Any]
) -> list[tuple[str, frozenset[str] | None]]:
    return [(row[0], _message_ids(saver, row[1], row[2])) for row in rows]


async def prune_superseded_checkpoints(saver: Any, thread_id: str) -> int:
    """Delete a conversation's checkpoints that a later checkpoint fully contains.

    Each checkpoint stores the whole message list, so keeping every step makes the
    database grow with the square of a conversation's length (Bug 51). Within one
    compaction epoch messages are only appended, so a checkpoint whose message IDs all
    appear in the next one adds nothing that paging back can show. Kept: the latest
    checkpoint with its pending writes (an open approval resumes from it) and the last
    checkpoint before every removal (/compact, /clear, edit, rewind), which is where
    `ConversationHistory._take_older_messages` finds an earlier epoch. Workflow graphs
    replay older checkpoints, so callers pass conversation threads only. Returns how
    many checkpoints were deleted.
    """
    if not isinstance(saver, AsyncSqliteSaver):
        return 0
    await saver.setup()
    prev: tuple[str, frozenset[str] | None] | None = None
    redundant: list[str] = []
    after = ""
    while True:
        async with (
            saver.lock,
            saver.conn.execute(
                "SELECT checkpoint_id, type, checkpoint FROM checkpoints "
                "WHERE thread_id = ? AND checkpoint_ns = '' AND checkpoint_id > ? "
                "ORDER BY checkpoint_id LIMIT ?",
                (thread_id, after, _PAGE),
            ) as cur,
        ):
            rows = list(await cur.fetchall())
        if not rows:
            break
        after = rows[-1][0]
        # Decoding a long history is CPU work; keep the event loop free for the turn.
        decoded = await asyncio.to_thread(_decode_page, saver, rows)
        for current in decoded:
            if prev is not None and prev[1] is not None and current[1] is not None:
                if prev[1] <= current[1]:
                    redundant.append(prev[0])
            prev = current
    if not redundant:
        return 0
    async with saver.lock:
        for start in range(0, len(redundant), _SQL_VARIABLES):
            chunk = redundant[start : start + _SQL_VARIABLES]
            marks = ",".join("?" * len(chunk))
            for table in ("writes", "checkpoints"):
                await saver.conn.execute(
                    f"DELETE FROM {table} WHERE thread_id = ? AND checkpoint_ns = '' "  # noqa: S608
                    f"AND checkpoint_id IN ({marks})",
                    (thread_id, *chunk),
                )
        await saver.conn.commit()
    return len(redundant)


async def quiet_reply(model: Any, messages: list[Any]) -> Any:
    """Keep the original reply and usage metadata without streaming into the parent turn."""
    return await model.ainvoke(messages, config={"tags": [TAG_NOSTREAM]})


def pause(request: dict[str, Any]) -> Any:
    return interrupt(request)


def attempt_id() -> str:
    info = get_runtime().execution_info
    assert info is not None
    return str(info.task_id)


def child_thread(step: str) -> str:
    caller = get_config()["configurable"]["thread_id"]
    return f"{caller}~{step}~{attempt_id()}"


WorkflowRun.GraphDriver(
    start=START,
    finish=END,
    graph=StateGraph,
    resume=lambda answer: Command(resume=answer),
    transient=InMemorySaver,
    pause=pause,
    attempt=attempt_id,
    child=child_thread,
    quiet=quiet_reply,
    suspended=GraphBubbleUp,
).install()
