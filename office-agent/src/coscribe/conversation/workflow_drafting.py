"""Workflow drafting: the tools through which the chat model drafts, revises and
tests a fixed workflow from what the conversation did, and the same draft for
the "save as workflow" button. It lives apart from ChatSessionLG because drafts
are one job with their own state (they live in the conversation's tool results);
the session keeps the model, the tools and the sockets.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Protocol, cast

from langchain_core.tools import BaseTool, InjectedToolCallId, StructuredTool

from ..browser_viewport import (
    DEFAULT_VIEWPORT,
    TEST_VIEWPORT,
    BrowserViewport,
    WorkflowTestViewport,
)
from ..config import Settings
from ..coordinator import CORE_TOOL_NAMES
from ..runtime import get_tool_metadata, tool_metadata
from ..runtime_lg import (
    ExecPolicy,
    WorkflowAgentRunner,
    chat_turn,
    keeps_tool_list_fixed,
    serialize_history_for_ws_lg,
    tool_name,
)
from ..runtime_lg import extract_text as _extract_text
from ..tool_titles import current_tool_name
from ..tools import (
    BROWSER_HOST,
    ScheduledTrigger,
    ScheduledTriggerStore,
    WorkspaceScope,
    browser_run,
    page_screenshot,
)
from ..workflows import (
    DraftFailed,
    StepContext,
    StepRecord,
    TaskSource,
    Workflow,
    WorkflowDraft,
    brings_outside_content,
    callable_tasks,
    draft_workflow,
    parse_workflow,
    revise_workflow,
    run_test,
    uses_browser,
    walk,
)
from .approval_scope import step_reviewer
from .approvals import ApprovalDecider
from .events import EventSink
from .step_rules import StepRules
from .turn_lock import TurnLock
from .turn_record import run_recorder

logger = logging.getLogger(__name__)

_PAGE_CHARS = 6000


def _draft_from(messages: list[Any], draft_id: str) -> dict[str, Any]:
    """The draft `draft_id` as its tool result reported it, or {} -- the
    conversation itself is where drafts live, so one survives a restart."""
    for message in reversed(messages):
        # A conversation saved before the rename (decision 0063) still holds the old ids.
        if not chat_turn.is_result(message) or current_tool_name(message.name or "") not in {
            "DraftWorkflow",
            "ReviseWorkflow",
        }:
            continue
        try:
            data = json.loads(_extract_text(message.content))
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict) and data.get("draft_id") == draft_id:
            return data if isinstance(data.get("workflow"), dict) else {}
    return {}


@asynccontextmanager
async def _test_page(
    thread: str, workflow: Workflow, size: BrowserViewport | None
) -> AsyncIterator[bool]:
    # A possible agent call needs the layout, but does not justify taking a screenshot.
    direct = uses_browser(workflow)
    if not direct and (size is None or not uses_browser(workflow, include_indirect=True)):
        yield False
        return
    # Hold the same tabs through the last picture, even if another test is queued.
    async with browser_run(thread):
        if direct:
            BROWSER_HOST.set_active(thread, True)
        viewport = WorkflowTestViewport(thread, size) if size else None
        token = TEST_VIEWPORT.set(viewport)
        try:
            yield direct
        finally:
            TEST_VIEWPORT.reset(token)
            # An agent may finish without using the page. Leave the chat alone then.
            if viewport is not None and viewport.used:
                BROWSER_HOST.release_viewport(thread)


async def _page_now(ctx: StepContext) -> str | None:
    snapshot = ctx.tools.get("ReadPage")
    if snapshot is None:
        return None
    try:
        text = str(await asyncio.to_thread(snapshot))
    except Exception as exc:  # noqa: BLE001 -- the failure itself is already reported
        return f"(couldn't read the page: {exc})"
    return text if len(text) <= _PAGE_CHARS else f"{text[:_PAGE_CHARS]}…"


class WorkflowDraftingHost(Protocol):
    """What drafting reads and calls on the session it drafts for."""

    @property
    def _assembly(self) -> Any: ...

    def history_scope(self) -> WorkspaceScope | None: ...

    thread_id: str
    settings: Settings
    workspace_root: Path
    extra_folders: list[Path]
    model: Any
    lg_agent: Any
    config: dict[str, Any]
    _base_tools: list[Callable[..., Any] | BaseTool]
    _extra_tools: list[Callable[..., Any] | BaseTool]
    _model_string: str
    _custom_providers: Any
    _gated_tool_risks: dict[str, str]
    _turn_lock: TurnLock
    _live_websocket: EventSink | None
    _turn_websocket: Any
    preapproved_tools: frozenset[str]

    @property
    def environment(self) -> str: ...

    def is_workflow_run(self) -> bool: ...

    def _next_draft_id(self) -> str: ...

    def _resolve_model(self, model_string: str) -> Any: ...

    @property
    def checkpointer(self) -> Any: ...

    @property
    def _approvals(self) -> ApprovalDecider: ...

    async def _run_pre_tool_use_hooks(self, name: str, args: dict[str, Any]) -> str | None: ...

    def _load_exec_policy(self) -> ExecPolicy: ...


class WorkflowDrafting:
    def __init__(self, host: WorkflowDraftingHost) -> None:
        self._host = host

    def _build_draft_workflow_tool(self) -> BaseTool:
        async def draft_workflow_tool(state: chat_turn.LiveTurn, name: str = "") -> str:
            # The graph's live state, not the checkpoint: mid-turn the
            # checkpoint doesn't hold this turn's tool calls yet.
            history = serialize_history_for_ws_lg(list(state.get("messages", [])))
            try:
                draft = await draft_workflow(
                    self._host.model,
                    history,
                    self.workflow_context(None).tools,
                    name.strip(),
                    self._callable_tasks(),
                )
            except DraftFailed as exc:
                return json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False)
            return json.dumps(
                {
                    "status": "drafted",
                    "draft_id": self._host._next_draft_id(),
                    **draft.to_dict(),
                    "environment": self._host.environment,
                    "next": "Test it now with TestWorkflow, unless it only sends or deletes "
                    "things the user hasn't agreed to repeat -- then ask first. Nothing is "
                    "saved: the user reviews it on a card after testing.",
                },
                ensure_ascii=False,
            )

        return StructuredTool.from_function(
            coroutine=draft_workflow_tool,
            name="DraftWorkflow",
            description=(
                "Draft a fixed workflow from what this conversation did: the tool calls "
                "that worked become fixed steps (values that change become inputs), with "
                "checks, and a model step only where judgment was used. For a task the "
                "user wants to repeat exactly -- a fixed, stable workflow. Nothing is "
                "saved: the user reviews the draft on a card and saves it. Needs this "
                "conversation to have done the task with tools already. Call it after "
                "the work is finished -- a draft made before more changes is already "
                "out of date -- then test it: TestWorkflow, and on a failure "
                "ReviseWorkflow with its draft_id and what failed, then test again, at "
                "most 3 rounds. Then tell the user whether the last test passed and, if "
                "not, what still fails. Call DraftWorkflow again only when the user asks "
                "for a new draft. If the task downloads files and the user hasn't said "
                "where those should be kept, ask them first: the draft makes that folder "
                "an input. `name`: a short name for it, or empty to let the draft name "
                "itself."
            ),
        )

    def _build_revise_workflow_tool(self) -> BaseTool:
        async def revise_workflow_tool(
            state: chat_turn.LiveTurn,
            request: str,
            task_id: str = "",
            draft_id: str = "",
        ) -> str:
            messages = list(state.get("messages", []))
            try:
                name, workflow, trigger = self._workflow_to_change(messages, task_id, draft_id)
                history = serialize_history_for_ws_lg(messages)
                tools = self.workflow_context(None).tools
                tasks = self._callable_tasks(trigger.trigger_id if trigger else None)
                draft = await revise_workflow(
                    self._host.model, name, workflow, request, history, tools, tasks
                )
            except DraftFailed as exc:
                return json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False)
            if trigger is None:
                previous = _draft_from(messages, draft_id)
                if draft.browser_viewport is None:
                    draft.browser_viewport = BrowserViewport.read(previous.get("browser_viewport"))
                return json.dumps(
                    {
                        "status": "drafted",
                        "draft_id": self._host._next_draft_id(),
                        **draft.to_dict(),
                        "environment": previous.get("environment"),
                        "next": "Test this version with TestWorkflow; the user reviews "
                        "it on a card after that.",
                    },
                    ensure_ascii=False,
                )
            return json.dumps(
                {
                    "status": "drafted",
                    "draft_id": self._host._next_draft_id(),
                    **draft.to_dict(),
                    "trigger_id": trigger.trigger_id,
                    "environment": trigger.environment,
                    "next": "Test this version with TestWorkflow; the user reviews the "
                    "changes on a card after that, and the task is unchanged until they "
                    "save them.",
                },
                ensure_ascii=False,
            )

        return StructuredTool.from_function(
            coroutine=revise_workflow_tool,
            name="ReviseWorkflow",
            description=(
                "Change a fixed workflow the way asked -- add, remove or edit steps, inputs "
                "or checks: a saved one (a scheduled task that runs steps; `task_id` from "
                "ListScheduledTasks) or a draft in this conversation (`draft_id` from "
                "DraftWorkflow, ReviseWorkflow or TestWorkflow). Nothing is saved: the "
                "user reviews the new version on a card, and a saved task keeps its "
                "schedule, runs and notes. `request`: the change, complete and specific -- "
                "the user's words, or after a failed test the step, its error and the fix. "
                "For a task that runs written instructions, or to change a task's name, "
                "schedule or approval setting, use EditScheduledTask."
            ),
        )

    def _build_test_workflow_tool(self) -> BaseTool:
        async def test_workflow_tool(
            state: chat_turn.LiveTurn,
            tool_call_id: Annotated[str, InjectedToolCallId],
            draft_id: str = "",
            task_id: str = "",
            inputs: dict[str, Any] | None = None,
            send_for_real: bool = False,
        ) -> str:
            messages = list(state.get("messages", []))
            if send_for_real and "TestWorkflow" in self._host.preapproved_tools:
                # Pre-approved means no one is watching (an unattended
                # investigation): no one has agreed to send for real.
                return json.dumps(
                    {"status": "refused", "error": "No one is here to agree to sending for "
                     "real. Report what the test checked and what it stopped before."},
                    ensure_ascii=False,
                )  # fmt: skip
            try:
                _name, data, trigger = self._workflow_to_change(messages, task_id, draft_id)
                workflow = parse_workflow(data)
                # A revision changes the saved steps, not the task's schedule settings.
                size = trigger.browser_viewport if trigger else (
                    BrowserViewport.read(_draft_from(messages, draft_id).get("browser_viewport"))
                    or DEFAULT_VIEWPORT
                )
            except (DraftFailed, ValueError, TypeError) as exc:
                return json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False)
            ctx = self.workflow_context(None)
            total = sum(1 for _ in walk(workflow.steps))
            finished: set[str] = set()

            async def report(record: StepRecord) -> None:
                if record.status != "running":
                    finished.add(record.step_id)
                await self._send_live(
                    {
                        "type": "workflow_test_progress",
                        "tool_call_id": tool_call_id,
                        "step": record.step_id,
                        "record": record.to_dict(),
                        "status": record.status,
                        "done": len(finished),
                        "total": total,
                    }
                )

            store = ScheduledTriggerStore(self._host.settings.state_dir)
            memory = store.memory.values(trigger.trigger_id) if trigger is not None else None
            thread = self._host.thread_id
            async with _test_page(thread, workflow, size) as capture_page:
                result = await run_test(
                    workflow, ctx, inputs, report, None, send_for_real=send_for_real, memory=memory,
                )
                if capture_page:
                    result["screenshot"] = await asyncio.to_thread(
                        page_screenshot, thread, Path(self._host.settings.state_dir)
                    )
                    if result["status"] == "failed":
                        result["page"] = await _page_now(ctx)
            result["next"] = {
                "passed": "Tell the user it passed; they review it on the card.",
                "stopped_at_approval": "It ran up to an approval step, or a step that asks "
                "for a value with no default, or one a rule of the workspace asks about, where a "
                "test stops; tell the user the steps before it passed.",
                "stopped_before_irreversible": "It ran up to a step that can't be taken back "
                "(stopped_before), where a test stops. Tell the user the steps before it "
                "passed. Only if they ask for the rest to be checked too, and agree that it "
                "really sends, test again with send_for_real=true.",
            }.get(
                result["status"],
                "Find the cause from the failed step, its error and the page, fix it with "
                "ReviseWorkflow (draft_id, and what failed and how to fix it), then test "
                "again. After 3 failed tests, stop and tell the user what keeps failing.",
            )
            key = {"draft_id": draft_id} if draft_id else {"task_id": task_id}
            return json.dumps({**key, **result}, ensure_ascii=False, default=str)

        tool = StructuredTool.from_function(
            coroutine=test_workflow_tool,
            name="TestWorkflow",
            description=(
                "Run a fixed workflow once for real to check it works: every step, in "
                "order, with real effects -- files written, pages clicked. Stops at the "
                "first failure, before an approval step, and before a step marked "
                "irreversible (it submits, sends, pays or deletes) unless `send_for_real` "
                "-- only when the user agreed to that. Reports each "
                "step's status, time, output and error, and for a failed browser workflow "
                "the page at that moment. Nothing is saved to a task's runs. `draft_id`: "
                "a draft from DraftWorkflow or ReviseWorkflow; or `task_id`: a saved "
                "task, to reproduce a failure. `inputs`: values for the workflow's inputs "
                "-- give realistic ones; an input left out takes its default."
            ),
        )
        tool_metadata(
            cast(Callable[..., Any], tool), risk_category="EXTERNAL", category="workflows"
        )
        return tool

    def _workflow_to_change(
        self, messages: list[Any], task_id: str, draft_id: str
    ) -> tuple[str, dict[str, Any], ScheduledTrigger | None]:
        """(name, workflow, the saved task or None for a new workflow) for a
        draft in this conversation or a saved task."""
        store = ScheduledTriggerStore(self._host.settings.state_dir)
        if draft_id:
            draft = _draft_from(messages, draft_id)
            if not draft:
                raise DraftFailed(f"There's no draft {draft_id!r} in this conversation.")
            # A draft of changes to a saved task stays one when it is revised
            # again, or the person is offered to save it as a second task.
            linked = store.load(str(draft["trigger_id"])) if draft.get("trigger_id") else None
            return str(draft.get("name") or ""), draft["workflow"], linked
        trigger = store.load(task_id)
        if trigger is None:
            raise DraftFailed(f"There's no scheduled task with id {task_id!r}.")
        if not trigger.workflow:
            raise DraftFailed(
                "That task runs written instructions, not fixed steps; "
                "change it with EditScheduledTask."
            )
        return trigger.name, trigger.workflow, trigger

    async def _send_live(self, event: dict[str, Any]) -> None:
        socket = self._host._live_websocket or self._host._turn_websocket
        if socket is None:
            return
        try:
            await socket.send_json(event)
        except Exception:  # noqa: BLE001 -- a gone tab only misses progress
            logger.debug("could not send %s", event.get("type"), exc_info=True)

    def workflow_context(self, model: str | None) -> StepContext:
        """What a workflow's steps run with: this thread's own tools and
        workspace scope, and `model` (else this session's) for model steps."""
        # A connector's tools are LangChain tools; the other LangChain tools
        # here (Agent, ReviewWork) need a running agent around them.
        tools: dict[str, Any] = {
            tool_name(t): t
            for t in [*self._host._base_tools, *self._host._extra_tools]
            if not isinstance(t, BaseTool)
            or (get_tool_metadata(cast(Any, t)).category or "").startswith("mcp:")
        }

        def make_model(step_model: str | None) -> Any:
            return self._host._resolve_model(step_model or model or self._host._model_string)

        all_tools = [*self._host._base_tools, *self._host._extra_tools]
        return StepContext(
            tools=tools,
            workspace_root=Path(self._host.workspace_root),
            state_dir=Path(self._host.settings.state_dir),
            make_model=make_model,
            extra_writable=self._host.settings.reach_of(list(self._host.extra_folders))[1],
            run_agent=self._agent_runner(all_tools, model),
            outside_tools=frozenset(
                tool_name(t)
                for t in all_tools
                if brings_outside_content(get_tool_metadata(cast(Any, t)).category)
            ),
            tasks=TaskSource(ScheduledTriggerStore(self._host.settings.state_dir)),
            read_tools=frozenset(
                tool_name(t)
                for t in all_tools
                if not isinstance(t, BaseTool)
                and get_tool_metadata(cast(Any, t)).risk_category == "READ"
            ),
            adds_steps=True,
            rules=StepRules(self._host),
        )

    def _agent_runner(self, tools: list[Any], model: str | None) -> WorkflowAgentRunner:
        """Agent steps run as sub-agents of this thread, under the person's rules."""
        host = self._host

        def resolve_model(step_model: str | None) -> tuple[str, Any]:
            chosen = step_model or model or host._model_string
            return chosen, host._resolve_model(chosen)

        return WorkflowAgentRunner(
            thread_id=host.thread_id,
            state_dir=Path(host.settings.state_dir),
            checkpointer=host.checkpointer,
            tools=tools,
            resolve_model=resolve_model,
            executor=(
                host.settings.workflow_agent_executor if host.is_workflow_run() else "langgraph"
            ),
            defer_tools=host.settings.defer_tools,
            core_tool_names=CORE_TOOL_NAMES,
            fixed_tool_names=frozenset(tool_name(t) for t in host._base_tools),
            keeps_tool_list_fixed=lambda m: keeps_tool_list_fixed(m, host._custom_providers),
            rules=StepRules(host),
            record_run=run_recorder(host.settings.state_dir, host.thread_id),
            review=step_reviewer(host),
        )

    async def draft_workflow(self, name_hint: str = "") -> WorkflowDraft:
        """A workflow draft distilled from this conversation, for the person
        to review before it's saved anywhere."""
        if self._host.is_workflow_run():
            raise DraftFailed("This is already a workflow run.")
        if self._host._turn_lock.locked():
            raise DraftFailed("Wait for the current reply to finish first.")
        state = await chat_turn.history_page(self._host.lg_agent, self._host.config)
        if state.paused:
            raise DraftFailed("Resolve the pending approval first.")
        history = state.transcript.visible(self._host.history_scope()).entries
        return await draft_workflow(
            self._host.model,
            history,
            self.workflow_context(None).tools,
            name_hint,
            self._callable_tasks(),
        )

    def _callable_tasks(self, leave_out: str | None = None) -> list[dict[str, Any]]:
        """The saved tasks a drafted step may run (decision 0035)."""
        return callable_tasks(ScheduledTriggerStore(self._host.settings.state_dir).list_all(),
                              leave_out)  # fmt: skip
