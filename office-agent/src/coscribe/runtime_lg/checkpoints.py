"""SQLite ownership and graph operations for the CLI and web hosts."""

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
