"""SQLite ownership and graph operations for the CLI and web hosts."""

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_config
from langgraph.constants import TAG_NOSTREAM
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import get_runtime
from langgraph.types import Command, interrupt

from ..workflows import WorkflowRun
from .chat_conversion import open_chat_store as open_checkpointer
from .checkpoint_store import (
    bound_thread,
    prune_all,
    prune_superseded_checkpoints,
    short_of_start,
)

__all__ = [
    "bound_thread",
    "open_checkpointer",
    "prune_all",
    "prune_superseded_checkpoints",
    "short_of_start",
]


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
