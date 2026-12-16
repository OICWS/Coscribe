"""The checkpoint executor for graph workflows. No import from runtime_lg:
it depends on this package, and the fixed PDF path needs neither executor.
"""

from __future__ import annotations

import asyncio
import contextvars
from collections.abc import Awaitable, Callable, Hashable
from dataclasses import dataclass
from typing import Annotated, Any, TypedDict, cast

from langchain_core.runnables.config import var_child_runnable_config

from .routing import Router, merge_state
from .run_state import RunState


@dataclass(frozen=True)
class GraphDriver:
    """The host installs its graph operations before using graph workflows."""

    start: str
    finish: str
    graph: Callable[[Any], Any]
    resume: Callable[[dict[str, Any]], Any]
    transient: Callable[[], Any]
    pause: Callable[[dict[str, Any]], Any]
    attempt: Callable[[], str]
    child: Callable[[str], str]
    quiet: Callable[[Any, list[Any]], Awaitable[Any]]
    suspended: type[BaseException]

    def install(self) -> None:
        global _driver, Suspended
        _driver = self
        Suspended = self.suspended


_driver: GraphDriver | None = None
Suspended: type[BaseException]


def _host() -> GraphDriver:
    if _driver is None:
        raise RuntimeError("Graph workflows need a host executor")
    return _driver


async def quiet_reply(model: Any, messages: list[Any]) -> Any:
    return await _host().quiet(model, messages)


def pause(request: dict[str, Any]) -> Any:
    return _host().pause(request)


def attempt_id() -> str:
    return _host().attempt()


def child_thread(step: str) -> str:
    return _host().child(step)


async def isolated(work: Awaitable[Any]) -> Any:
    """Preserve the host session, but don't register a called run as a subgraph."""

    async def execute() -> Any:
        return await work

    context = contextvars.copy_context()
    context.run(var_child_runnable_config.set, None)
    return await asyncio.create_task(execute(), context=context)


@dataclass(frozen=True)
class Answer:
    value: dict[str, Any]


@dataclass(frozen=True)
class Position:
    data: dict[str, Any]
    pending: tuple[str, ...]
    waiting: dict[str, Any] | None
    failed: bool

    @classmethod
    def read(cls, state: Any) -> Position:
        # A failed step may still carry the interrupt it was answering.
        failed = bool(state.next) and any(t.error or not t.interrupts for t in state.tasks)
        return cls(state.values or {}, state.next, RunState.from_checkpoint(state).waiting, failed)


@dataclass(frozen=True)
class RetryPoint:
    config: dict[str, Any]


class Runner:
    """A compiled plan bound to one checkpoint thread and step limit."""

    def __init__(self, compiled: Any, thread: str, limit: int):
        self.compiled = compiled
        self.config: dict[str, Any] = {
            "configurable": {"thread_id": thread},
            "recursion_limit": limit,
        }

    async def position(self, point: RetryPoint | None = None) -> Position:
        state = await self.compiled.aget_state(point.config if point else self.config)
        return Position.read(state)

    async def answer(self, fields: dict[str, Any]) -> Answer:
        state = await self.compiled.aget_state(self.config)
        # Replays match answers by position. Also require the original call identity.
        asked = next(
            (i.value for t in state.tasks for i in t.interrupts if isinstance(i.value, dict)), {}
        )
        return Answer({**fields, "call_id": asked.get("call_id")})

    async def checkpoint_id(self) -> str:
        state = await self.compiled.aget_state(self.config)
        return str(state.config["configurable"]["checkpoint_id"])

    async def latest(self, target: str) -> RetryPoint | None:
        async for snapshot in self.compiled.aget_state_history(self.config):
            if snapshot.next == (target,):
                return RetryPoint(
                    {**snapshot.config, "recursion_limit": self.config["recursion_limit"]}
                )
        return None

    async def execute(
        self, payload: dict[str, Any] | Answer | None, point: RetryPoint | None = None
    ) -> None:
        data: Any = _host().resume(payload.value) if isinstance(payload, Answer) else payload
        await self.compiled.ainvoke(data, point.config if point else self.config)


class StepState(TypedDict):
    values: Annotated[dict[str, Any], merge_state]
    # Per loop id: {"index", "items", "results", "started_at"} of its
    # current pass.
    loops: Annotated[dict[str, Any], merge_state]
    # Per step id: how it was last healed in this run (decision 0030), for its later passes.
    healed: Annotated[dict[str, Any], merge_state]
    # Per memory name: what this run's remember steps keep (decision 0034).
    remembered: Annotated[dict[str, Any], merge_state]
    # Per step id, in its current pass: {"route", "tries", "started"} -- where the run goes from
    # it and how many of its tries have failed (decision 0032). Each try is its own graph step,
    # so a pause during one resumes that try, not the first.
    attempts: Annotated[dict[str, Any], merge_state]
    # Per step id: the steps the run added for it (decision 0042), for its later passes.
    added: Annotated[dict[str, Any], merge_state]


class Plan:
    def __init__(self) -> None:
        self.finish = _host().finish
        self._graph = _host().graph(StepState)

    def step(self, key: str, work: Callable[[StepState], Awaitable[dict[str, Any]]]) -> None:
        self._graph.add_node(key, cast(Any, work))

    def follow(self, key: str, target: str) -> None:
        self._graph.add_edge(key, target)

    def branch(self, key: str, route: Router, paths: dict[str, str]) -> None:
        destinations: dict[Hashable, str] = {k: v for k, v in paths.items()}
        self._graph.add_conditional_edges(key, cast(Any, route), destinations)

    def bind(self, entry: str, store: Any, thread: str, limit: int) -> Runner:
        self._graph.add_edge(_host().start, entry)
        return Runner(self._graph.compile(checkpointer=store), thread, limit)


def transient_store() -> Any:
    return _host().transient()
