"""What a conversation decides about one gated tool call, as a table.

`ChatSessionLG._decide_action_request` decides what runs without asking, so before it is
split (the scale assessment, section 4) every combination that changes its answer is
written down here. `ROWS` holds the precedence of a stop, a hook veto, an exec-policy rule,
plan mode, the standing approvals (pre-approved, Accept Edits, a scheduled run's tier) and,
last, asking a person or refusing because nobody is there. `AUTO_ROWS` holds Auto mode's
reviewer (its verdict is given) and the pause after its blocks, `REPLY_ROWS` what the real
reviewer code makes of each answer, an error or an odd reply, `ASKED_ROWS` what it is shown,
`CODE_ROWS` the code module's allowances for a sub-agent, and `QUESTION_ROWS` the tools
that answer with "respond" instead of "reject".
Each row is run through the real method with a fake socket; the decision, the audit record
and whether the call was announced are all checked. A row changes only when the decision it
names is changed on purpose.
"""

from __future__ import annotations

import asyncio
import copy
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from coscribe.code_runtime import CodePermissions
from coscribe.config import Settings
from coscribe.conversation import WorkspaceFolders, approval_scope, question_answer
from coscribe.conversation import session as session_module
from coscribe.conversation.approvals import PLAN_TASKS_MARKER
from coscribe.conversation.session import ChatSessionLG, _SubAgentApprovalChannel
from coscribe.runtime import empty_hooks_config
from coscribe.runtime_lg.audit import AuditLog
from coscribe.runtime_lg.auto_review import REVIEWER_INSTRUCTIONS, Verdict
from coscribe.tools import TaskToolkit
from coscribe.tools.bookkeeping.subagent_tasks import SubAgentTask
from coscribe.tools.exec import Capabilities
from coscribe.tools.exec import commands as commands_module
from tests.environment_helpers import in_environment

from .wire_check import check_event

READ, LOCAL, EXEC, EXTERNAL = "Read", "DeleteFile", "RunPython", "send_email"
CODE_COMMAND, CODE_CHANGE = "run_code_command", "apply_code_change"
COMMAND = "RunCommandInBackground"
BACKGROUND = "RunScriptInBackground"
RISKS = {
    LOCAL: "WRITE_LOCAL",
    EXEC: "EXEC",
    EXTERNAL: "EXTERNAL",
    CODE_COMMAND: "EXEC",
    CODE_CHANGE: "WRITE_LOCAL",
    COMMAND: "EXEC",
    BACKGROUND: "EXEC",
}


class _Model(BaseChatModel):
    def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
        return self

    def _generate(self, messages: list[BaseMessage], **kwargs: Any) -> ChatResult:
        raise AssertionError("a decision never calls the model")

    @property
    def _llm_type(self) -> str:
        return "unused"


class _ContextWindow:
    def get_context_window(self, model: str) -> int:
        return 128000


class _Socket:
    """A client connection; `can_resolve_approvals = False` is an unattended run."""

    def __init__(self, attended: bool) -> None:
        self.can_resolve_approvals = attended
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        check_event(data)
        self.sent.append(data)


def _session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ChatSessionLG:
    monkeypatch.setattr(
        session_module, "resolve_chat_model", lambda name, custom_providers=None: _Model()
    )
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        default_model="fake:model",
        workspace_root=tmp_path / "workspace",
        state_dir=tmp_path / "state",
        skills_dir=tmp_path / "skills",
        memory_path=tmp_path / "MEMORY.md",
        auto_title_threads=False,
        prompt_suggestions=False,
        folder_briefs=False,
        save_offers=False,
        default_permission_mode="manual",
        exec_policy_path=tmp_path / "exec_policy.json",
    )
    (tmp_path / "workspace").mkdir(parents=True, exist_ok=True)
    session = ChatSessionLG(
        thread_id="t1",
        settings=settings,
        context_window_client=_ContextWindow(),
        custom_providers={},
        extra_tools=[],
        checkpointer=InMemorySaver(),
        hooks_config=empty_hooks_config(),
        enabled_skill_names=set(),
        workspace_root=tmp_path / "workspace",
    )
    session._gated_tool_risks = dict(RISKS)
    return session


@dataclass
class Row:
    """One situation and what the conversation decides in it."""

    tool: str
    decision: str
    reason: str | None  # the audit record's reason; None when nothing is logged
    stop: bool = False
    veto: str | None = None
    exec_rule: str | None = None  # "forbidden", "allow", "prompt" for the script's text
    plan: bool = False
    preapproved: bool = False
    accept_edits: bool = False
    run_mode: str | None = None  # a scheduled run's approval tier: "skip" or "auto"
    attended: bool = True
    human: bool | None = None  # the person's answer, when the conversation asks
    announced: bool = False  # a `tool_started` message goes to the client
    asked: bool = False  # an `approval_required` message goes to the client
    sandboxed: bool = False  # the command sandbox is set up
    unelevated: bool = False  # ... in the mode without an administrator
    online: bool = False  # the conversation's environment has Full network
    folder_rule: str | None = None  # the workspace's settings.json lists the tool: deny/ask/allow
    folder_accepted: bool = True  # ... and the person accepted it


ROWS: dict[str, Row] = {
    # -- a stop request and a hook veto come first, whatever else is set
    "stop_before_everything": Row(LOCAL, "reject", None, stop=True, preapproved=True),
    "veto_on_a_tool_that_is_not_gated": Row(READ, "reject", "hook_veto", veto="no reading"),
    "veto_beats_preapproved": Row(LOCAL, "reject", "hook_veto", veto="no", preapproved=True),
    "veto_beats_a_run_that_skips_approval": Row(
        EXEC, "reject", "hook_veto", veto="no", run_mode="skip"
    ),
    # -- a tool that is not gated is approved, plan mode or not
    "not_gated": Row(READ, "approve", None),
    "not_gated_in_plan_mode": Row(READ, "approve", None, plan=True),
    # -- plan mode refuses every gated call, and the standing approvals do not lift it
    "plan_refuses_a_gated_call": Row(LOCAL, "reject", "plan_mode", plan=True),
    "plan_beats_preapproved": Row(LOCAL, "reject", "plan_mode", plan=True, preapproved=True),
    "plan_beats_accept_edits": Row(LOCAL, "reject", "plan_mode", plan=True, accept_edits=True),
    "plan_beats_a_run_that_skips_approval": Row(
        EXEC, "reject", "plan_mode", plan=True, run_mode="skip"
    ),
    # -- the exec policy applies to scripts only, and "forbidden" comes before plan mode
    "exec_forbidden": Row(EXEC, "reject", "exec_policy", exec_rule="forbidden"),
    "exec_forbidden_beats_plan_mode": Row(
        EXEC, "reject", "exec_policy", exec_rule="forbidden", plan=True
    ),
    "exec_forbidden_beats_preapproved": Row(
        EXEC, "reject", "exec_policy", exec_rule="forbidden", preapproved=True
    ),
    "exec_forbidden_beats_a_run_that_skips_approval": Row(
        EXEC, "reject", "exec_policy", exec_rule="forbidden", run_mode="skip"
    ),
    "exec_allow": Row(EXEC, "approve", "exec_policy", exec_rule="allow", announced=True),
    "exec_allow_does_not_lift_plan_mode": Row(
        EXEC, "reject", "plan_mode", exec_rule="allow", plan=True
    ),
    "exec_allow_works_unattended": Row(
        EXEC, "approve", "exec_policy", exec_rule="allow", attended=False, announced=True
    ),
    "exec_prompt_rule_still_asks": Row(
        EXEC, "approve", "human", exec_rule="prompt", human=True, asked=True
    ),
    "exec_forbidden_holds_for_a_background_script": Row(
        BACKGROUND, "reject", "exec_policy", exec_rule="forbidden", run_mode="skip"
    ),
    "exec_allow_still_asks_for_a_background_script": Row(
        BACKGROUND, "approve", "human", exec_rule="allow", human=True, asked=True
    ),
    "a_rule_for_scripts_is_ignored_for_other_tools": Row(
        LOCAL, "approve", "human", exec_rule="forbidden", human=True, asked=True
    ),
    # -- standing approvals, with the reason each one is logged under
    "preapproved": Row(LOCAL, "approve", "preapproved", preapproved=True, announced=True),
    "preapproved_covers_every_risk": Row(
        EXTERNAL, "approve", "preapproved", preapproved=True, announced=True
    ),
    "preapproved_works_unattended": Row(
        EXEC, "approve", "preapproved", preapproved=True, attended=False, announced=True
    ),
    "preapproved_is_logged_before_accept_edits": Row(
        LOCAL, "approve", "preapproved", preapproved=True, accept_edits=True, announced=True
    ),
    "accept_edits_approves_a_local_write": Row(
        LOCAL, "approve", "accept_edits", accept_edits=True, announced=True
    ),
    "accept_edits_still_asks_for_a_script": Row(
        EXEC, "approve", "human", accept_edits=True, human=True, asked=True
    ),
    "accept_edits_still_asks_for_an_external_action": Row(
        EXTERNAL, "reject", "human", accept_edits=True, human=False, asked=True
    ),
    "a_run_that_skips_approval_approves_every_risk": Row(
        EXEC, "approve", "approval_mode_skip", run_mode="skip", announced=True
    ),
    "a_run_that_skips_approval_works_unattended": Row(
        EXTERNAL, "approve", "approval_mode_skip", run_mode="skip", attended=False, announced=True
    ),
    "a_run_in_auto_approves_a_local_write": Row(
        LOCAL, "approve", "approval_mode_auto", run_mode="auto", announced=True
    ),
    # The reviewer (decision 0062) gives no answer here: the person decides, as in Auto mode.
    "a_run_in_auto_asks_for_a_script_its_reviewer_left": Row(
        EXEC, "reject", "human", run_mode="auto", human=False, asked=True
    ),
    "a_run_in_auto_refuses_a_script_its_reviewer_left_when_nobody_is_there": Row(
        EXEC, "reject", "unattended", run_mode="auto", attended=False
    ),
    # -- nothing decided it: ask a person, or refuse when nobody can answer
    "ask_and_the_person_approves": Row(LOCAL, "approve", "human", human=True, asked=True),
    "ask_and_the_person_refuses": Row(LOCAL, "reject", "human", human=False, asked=True),
    "unattended_refuses_instead_of_waiting": Row(LOCAL, "reject", "unattended", attended=False),
    # -- a command outside the sandbox runs as the person, so only the person approves it
    "a_command_outside_the_sandbox_asks_even_when_preapproved": Row(
        COMMAND, "approve", "human", preapproved=True, human=True, asked=True
    ),
    "a_command_outside_the_sandbox_asks_under_accept_edits": Row(
        COMMAND, "reject", "human", accept_edits=True, human=False, asked=True
    ),
    # A run's "skip" is Bypass mode's equal (decision 0062), behind its setting.
    "a_command_outside_the_sandbox_runs_in_a_run_that_skips_approval": Row(
        COMMAND, "approve", "approval_mode_skip", run_mode="skip", attended=False, announced=True
    ),
    "a_sandboxed_command_follows_the_standing_approvals": Row(
        COMMAND, "approve", "preapproved", preapproved=True, sandboxed=True, announced=True
    ),
    "a_sandboxed_command_the_person_refuses": Row(
        COMMAND, "reject", "human", sandboxed=True, human=False, asked=True
    ),
    # -- the sandbox reads most files, so online it could send them out: the person approves
    "an_online_sandboxed_command_asks_even_when_preapproved": Row(
        COMMAND, "reject", "human", preapproved=True, sandboxed=True, online=True, asked=True
    ),
    # -- the unelevated sandbox reads everything and is offline only by its environment
    "an_unelevated_sandboxed_command_asks_even_when_preapproved": Row(
        COMMAND, "reject", "human", preapproved=True, sandboxed=True, unelevated=True, asked=True
    ),
    # -- the workspace's accepted settings.json: after the person's exec policy, before the rest
    "a_folder_deny": Row(EXEC, "reject", "workspace_settings", folder_rule="deny"),
    "a_folder_deny_beats_a_run_that_skips_approval": Row(
        EXEC, "reject", "workspace_settings", folder_rule="deny", run_mode="skip"
    ),
    "exec_forbidden_beats_a_folder_allow": Row(
        EXEC, "reject", "exec_policy", exec_rule="forbidden", folder_rule="allow"
    ),
    "a_folder_allow": Row(
        EXEC, "approve", "workspace_settings", folder_rule="allow", announced=True
    ),
    "a_folder_allow_works_unattended": Row(
        EXEC, "approve", "workspace_settings", folder_rule="allow", attended=False, announced=True
    ),
    "a_folder_allow_does_not_lift_plan_mode": Row(
        EXEC, "reject", "plan_mode", folder_rule="allow", plan=True
    ),
    "a_folder_allow_does_not_approve_a_command_outside_the_sandbox": Row(
        COMMAND, "reject", "human", folder_rule="allow", human=False, asked=True
    ),
    "a_folder_ask_beats_preapproved": Row(
        LOCAL, "approve", "human", folder_rule="ask", preapproved=True, human=True, asked=True
    ),
    "a_folder_rule_not_accepted_is_ignored": Row(
        EXEC, "approve", "human", folder_rule="deny", folder_accepted=False, human=True, asked=True
    ),
}


# The rule that sent a row's call to a person, for the rows where it isn't the approval mode
# in force; a row that asks no one has none.
ASKED_BECAUSE: dict[str, str] = {
    "a_command_outside_the_sandbox_asks_even_when_preapproved": "command_unsandboxed",
    "a_command_outside_the_sandbox_asks_under_accept_edits": "command_unsandboxed",
    "a_folder_allow_does_not_approve_a_command_outside_the_sandbox": "command_unsandboxed",
    "an_unelevated_sandboxed_command_asks_even_when_preapproved": "command_unsandboxed",
    "an_online_sandboxed_command_asks_even_when_preapproved": "command_online",
    "a_folder_ask_beats_preapproved": "workspace_rule",
    "a_run_in_auto_asks_for_a_script_its_reviewer_left": "auto_review_no_answer",
    "a_run_in_auto_refuses_a_script_its_reviewer_left_when_nobody_is_there": (
        "auto_review_no_answer"
    ),
}


def _asked_because(name: str, row: Row) -> str | None:
    if row.reason not in ("human", "unattended"):
        return None
    return ASKED_BECAUSE.get(name, "approval_mode")


async def _decide(
    session: ChatSessionLG,
    tool: str,
    socket: Any,
    *,
    answer: Any = None,
    args: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the decision and answer whatever it asks: an approval card with `bool(answer)`
    (a refusal when the row has no answer, so a decision that asks by mistake fails the
    assertions instead of hanging), a question or plan or draft with `answer` itself."""
    request = {
        "name": tool,
        "args": copy.deepcopy(args)
        if args is not None
        else {"script": "print(1)", "path": "a.txt"},
    }

    async def run() -> dict[str, Any]:
        task = asyncio.create_task(session._decide_action_request(request, socket))
        while not task.done():
            for future in list(session._pending_approvals.values()):
                if not future.done():
                    future.set_result(bool(answer))
            for future in list(session._pending_questions.values()):
                if not future.done():
                    future.set_result(answer)
            await asyncio.sleep(0)
        return task.result()  # type: ignore[no-any-return]

    return await asyncio.wait_for(run(), timeout=10)


def _write_exec_rule(session: ChatSessionLG, decision: str | None) -> None:
    if decision is None:
        return
    rules = [{"pattern": ".", "decision": decision, "justification": "by the policy"}]
    session.settings.exec_policy_path.write_text(  # type: ignore[union-attr]
        json.dumps({"rules": rules}), encoding="utf-8"
    )


def _write_folder_rule(session: ChatSessionLG, row: Row) -> None:
    if row.folder_rule is None:
        return
    folder = Path(session.workspace_root)
    (folder / ".coscribe").mkdir(parents=True, exist_ok=True)
    settings = {"permissions": {row.folder_rule: [row.tool, "other_tool(*)"]}}
    (folder / ".coscribe" / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    if row.folder_accepted:
        WorkspaceFolders(session.settings.state_dir).accept(folder)


def _veto(monkeypatch: pytest.MonkeyPatch, session: ChatSessionLG, reason: str | None) -> None:
    async def veto(tool: str, args: dict[str, Any]) -> str | None:
        return reason

    monkeypatch.setattr(session, "_run_pre_tool_use_hooks", veto)


def _sent(socket: _Socket, kind: str) -> int:
    return sum(1 for message in socket.sent if message["type"] == kind)


@pytest.mark.parametrize("name", sorted(ROWS))
async def test_the_decision_for_one_situation(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = ROWS[name]
    session = _session(tmp_path, monkeypatch)
    session._stop_requested = row.stop
    session.plan_mode = row.plan
    session.accept_edits = row.accept_edits
    session.run_approval_mode = row.run_mode
    # A run's "skip" holds only while Settings allows Bypass mode (decision 0062).
    session.settings.allow_bypass_mode = row.run_mode == "skip"
    session.preapproved_tools = frozenset({row.tool}) if row.preapproved else frozenset()
    _write_exec_rule(session, row.exec_rule)
    _write_folder_rule(session, row)
    _veto(monkeypatch, session, row.veto)
    sandbox = Path("codex.exe") if row.sandboxed else None
    monkeypatch.setattr(approval_scope, "sandbox_codex", lambda state_dir: sandbox)
    mode = "unelevated" if row.unelevated else "elevated"
    monkeypatch.setattr(approval_scope, "sandbox_mode", lambda state_dir: mode)
    assumed: Counter[str] = Counter()
    monkeypatch.setattr(commands_module, "_SANDBOX_ASSUMED", assumed)
    if row.online:
        in_environment(session.settings.state_dir, "t1", network={"mode": "full", "domains": []})
    socket = _Socket(row.attended)

    result = await _decide(session, row.tool, socket, answer=row.human)

    assert result["type"] == row.decision
    logged = AuditLog(session.settings.state_dir).read_all()
    assert [entry.reason for entry in logged] == ([row.reason] if row.reason else [])
    assert [entry.decision for entry in logged] == ([row.decision] if row.reason else [])
    asked_because = _asked_because(name, row)
    assert [entry.asked_because for entry in logged] == ([asked_because] if row.reason else [])
    cards = [message for message in socket.sent if message["type"] == "approval_required"]
    assert [card["asked_because"] for card in cards] == ([asked_because] if row.asked else [])
    sent = [message["type"] for message in socket.sent]
    assert ("tool_started" in sent) is row.announced
    assert ("approval_required" in sent) is row.asked
    assert not session._pending_approvals
    # Only a command approved without the person counts on the sandbox; a rejected one, one
    # the person approved or one approved knowing it runs outside it leaves nothing for a later
    # command to inherit.
    held = row.sandboxed and not row.unelevated and not row.online
    by_sandbox = row.tool == COMMAND and row.decision == "approve" and row.reason != "human"
    by_sandbox = by_sandbox and held
    assert assumed["t1"] == (1 if by_sandbox else 0)


async def test_a_refusal_carries_the_reason_the_model_is_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, monkeypatch)
    session.plan_mode = True
    session.settings.exec_policy_path.write_text(  # type: ignore[union-attr]
        json.dumps({"rules": [{"pattern": ".", "decision": "forbidden", "justification": "no"}]}),
        encoding="utf-8",
    )
    socket = _Socket(attended=True)
    request = {"name": LOCAL, "args": {}}

    plan = await session._decide_action_request(request, socket)
    script = await session._decide_action_request({"name": EXEC, "args": {"script": "x"}}, socket)

    assert "Plan mode is active" in plan["message"]
    assert script["type"] == "reject"
    assert script["message"] == "Auto mode blocked this: no"


async def test_a_write_whose_switch_is_off_is_refused_before_anyone_is_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, monkeypatch)
    Capabilities(session.settings.state_dir).set("files", False)
    socket = _Socket(attended=True)
    request = {"name": LOCAL, "args": {"path": "a.txt", "content": "x"}}

    write = await session._decide_action_request(request, socket)
    script = asyncio.create_task(
        session._decide_action_request({"name": EXEC, "args": {"script": "x"}}, socket)
    )
    await asyncio.sleep(0.05)

    assert write["type"] == "reject" and "Settings › Capabilities" in write["message"]
    assert _sent(socket, "approval_required") == 1, "the script is its own switch and still asks"
    assert AuditLog(session.settings.state_dir).read_all()[-1].reason == "capability_off"
    script.cancel()


# ---------------------------------------------------------------------------
# Auto mode: a reviewer model decides what the standing approvals did not
# ---------------------------------------------------------------------------

REASON = "it only touches the folder"


@dataclass
class AutoRow:
    """One situation under Auto mode: what the reviewer says and what follows."""

    tool: str
    decision: str
    reasons: list[str]  # the audit records' reasons, in order
    reviewer: str = "silent"  # "allow", "block" or "silent" (no answer)
    in_row: int = 0  # blocks in a row before the call
    total: int = 0  # blocks in all before the call
    paused: bool = False
    auto_mode: bool = True
    plan: bool = False
    preapproved: bool = False
    accept_edits: bool = False
    exec_rule: str | None = None
    veto: str | None = None
    run_mode: str | None = None
    attended: bool = True
    human: bool | None = None
    consulted: bool = False  # the reviewer is asked
    announced: bool = False
    asked: bool = False
    note: str | None = None  # a part of the reviewer's note on the approval card
    message: str | None = None  # a part of the refusal the model reads
    in_row_after: int | None = None  # None: unchanged
    total_after: int | None = None
    paused_after: bool | None = None


AUTO_ROWS: dict[str, AutoRow] = {
    # -- the reviewer's answer
    "reviewer_allows": AutoRow(
        LOCAL, "approve", ["auto_review"], "allow", consulted=True, announced=True
    ),
    "reviewer_allows_any_risk": AutoRow(
        EXTERNAL, "approve", ["auto_review"], "allow", consulted=True, announced=True
    ),
    "an_allow_ends_the_run_of_blocks_but_not_the_total": AutoRow(
        LOCAL,
        "approve",
        ["auto_review"],
        "allow",
        in_row=2,
        total=5,
        consulted=True,
        announced=True,
        in_row_after=0,
        total_after=5,
    ),
    "reviewer_blocks": AutoRow(
        LOCAL,
        "reject",
        ["auto_review_block"],
        "block",
        consulted=True,
        message=f"Auto mode blocked this: {REASON}",
        in_row_after=1,
        total_after=1,
    ),
    "a_second_block_in_a_row_still_refuses": AutoRow(
        LOCAL,
        "reject",
        ["auto_review_block"],
        "block",
        in_row=1,
        total=1,
        consulted=True,
        in_row_after=2,
        total_after=2,
    ),
    "no_answer_from_the_reviewer_asks_a_person": AutoRow(
        LOCAL,
        "approve",
        ["human"],
        consulted=True,
        human=True,
        asked=True,
        note="gave no answer",
        in_row=2,
        total=7,
    ),
    # -- three blocks in a row, or twenty in all, pause Auto mode and ask
    "the_third_block_in_a_row_pauses_and_asks": AutoRow(
        LOCAL,
        "reject",
        ["auto_review_block", "human"],
        "block",
        in_row=2,
        total=2,
        consulted=True,
        human=False,
        asked=True,
        note=f"kept blocking actions, so it's asking you: {REASON}",
        in_row_after=3,
        total_after=3,
        paused_after=True,
    ),
    "approving_after_the_pause_resumes_auto_mode": AutoRow(
        LOCAL,
        "approve",
        ["auto_review_block", "human"],
        "block",
        in_row=2,
        total=2,
        consulted=True,
        human=True,
        asked=True,
        note="kept blocking actions",
        in_row_after=0,
        total_after=3,
        paused_after=False,
    ),
    "the_nineteenth_block_in_all_still_refuses": AutoRow(
        LOCAL,
        "reject",
        ["auto_review_block"],
        "block",
        in_row=0,
        total=18,
        consulted=True,
        in_row_after=1,
        total_after=19,
    ),
    "the_twentieth_block_in_all_pauses_and_restarts_the_count": AutoRow(
        LOCAL,
        "reject",
        ["auto_review_block", "human"],
        "block",
        in_row=0,
        total=19,
        consulted=True,
        human=False,
        asked=True,
        note="kept blocking actions",
        in_row_after=1,
        total_after=0,
        paused_after=True,
    ),
    "a_paused_auto_mode_asks_without_the_reviewer": AutoRow(
        LOCAL,
        "approve",
        ["human"],
        "allow",
        paused=True,
        in_row=3,
        human=True,
        asked=True,
        in_row_after=0,
        paused_after=False,
    ),
    "auto_mode_off_asks_without_the_reviewer": AutoRow(
        LOCAL, "approve", ["human"], "allow", auto_mode=False, human=True, asked=True
    ),
    # -- the reviewer comes after everything that decides without it
    "preapproved_comes_before_the_reviewer": AutoRow(
        LOCAL, "approve", ["preapproved"], "block", preapproved=True, announced=True
    ),
    "accept_edits_comes_before_the_reviewer": AutoRow(
        LOCAL, "approve", ["accept_edits"], "block", accept_edits=True, announced=True
    ),
    "plan_mode_comes_before_the_reviewer": AutoRow(
        LOCAL, "reject", ["plan_mode"], "allow", plan=True
    ),
    "exec_forbidden_comes_before_the_reviewer": AutoRow(
        EXEC, "reject", ["exec_policy"], "allow", exec_rule="forbidden"
    ),
    "exec_allow_comes_before_the_reviewer": AutoRow(
        EXEC, "approve", ["exec_policy"], "block", exec_rule="allow", announced=True
    ),
    "a_hook_veto_comes_before_the_reviewer": AutoRow(
        LOCAL, "reject", ["hook_veto"], "allow", veto="no"
    ),
    # -- a run whose task approves "auto" hands the reviewer what its tier doesn't cover
    "a_scheduled_auto_run_hands_code_to_the_reviewer": AutoRow(
        EXEC, "approve", ["auto_review"], "allow", run_mode="auto", consulted=True, announced=True
    ),
    "a_scheduled_manual_run_keeps_its_tier_and_skips_the_reviewer": AutoRow(
        EXEC, "reject", ["human"], "allow", run_mode="manual", human=False, asked=True
    ),
    # -- nobody is there: the reviewer still answers, and a refusal is the last resort
    "reviewer_allows_when_unattended": AutoRow(
        EXEC, "approve", ["auto_review"], "allow", attended=False, consulted=True, announced=True
    ),
    "reviewer_blocks_when_unattended": AutoRow(
        EXEC,
        "reject",
        ["auto_review_block"],
        "block",
        attended=False,
        consulted=True,
        message="Auto mode blocked this",
        in_row_after=1,
        total_after=1,
    ),
    "the_third_block_unattended_pauses_and_refuses": AutoRow(
        EXEC,
        "reject",
        ["auto_review_block", "unattended"],
        "block",
        in_row=2,
        total=2,
        attended=False,
        consulted=True,
        message="No one is available to approve this",
        in_row_after=3,
        total_after=3,
        paused_after=True,
    ),
    "no_answer_unattended_refuses": AutoRow(
        EXEC,
        "reject",
        ["unattended"],
        attended=False,
        consulted=True,
        message="No one is available to approve this",
    ),
}


@pytest.mark.parametrize("name", sorted(AUTO_ROWS))
async def test_the_decision_under_auto_mode(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = AUTO_ROWS[name]
    session = _session(tmp_path, monkeypatch)
    session.auto_mode = row.auto_mode
    session.plan_mode = row.plan
    session.accept_edits = row.accept_edits
    session.run_approval_mode = row.run_mode
    # A run's "skip" holds only while Settings allows Bypass mode (decision 0062).
    session.settings.allow_bypass_mode = row.run_mode == "skip"
    session.preapproved_tools = frozenset({row.tool}) if row.preapproved else frozenset()
    session._auto_paused = row.paused
    session._auto_blocks_in_row = row.in_row
    session._auto_blocks_total = row.total
    _write_exec_rule(session, row.exec_rule)
    _veto(monkeypatch, session, row.veto)
    verdicts = {
        "allow": Verdict(True, REASON),
        "block": Verdict(False, REASON),
        "silent": None,
    }
    asked_reviewer: list[str] = []

    async def reviewer(
        tool: str, args: dict[str, Any], *, delegated_task: str = "", where: str = ""
    ) -> Verdict | None:
        asked_reviewer.append(tool)
        return verdicts[row.reviewer]

    monkeypatch.setattr(session, "_auto_review", reviewer)
    socket = _Socket(row.attended)

    result = await _decide(session, row.tool, socket, answer=row.human)

    assert result["type"] == row.decision
    if row.message is not None:
        assert row.message in result["message"]
    logged = AuditLog(session.settings.state_dir).read_all()
    assert [entry.reason for entry in logged] == row.reasons
    assert bool(asked_reviewer) is row.consulted
    assert _sent(socket, "tool_started") == (1 if row.announced else 0)
    cards = [m for m in socket.sent if m["type"] == "approval_required"]
    assert len(cards) == (1 if row.asked else 0)
    if row.note is not None:
        assert row.note in cards[0]["reviewer_note"]
    elif cards:
        assert cards[0]["reviewer_note"] is None
    assert session._auto_blocks_in_row == (
        row.in_row if row.in_row_after is None else row.in_row_after
    )
    assert session._auto_blocks_total == (row.total if row.total_after is None else row.total_after)
    assert session._auto_paused is (row.paused if row.paused_after is None else row.paused_after)
    assert not session._pending_approvals


# ---------------------------------------------------------------------------
# The code module's allowances for a sub-agent's commands and file changes
# ---------------------------------------------------------------------------


@dataclass
class CodeRow:
    """One code-module call from a sub-agent task and whether it needs a card."""

    tool: str
    decision: str
    reasons: list[str]
    channel: bool = True  # the call comes from a sub-agent task (not the conversation itself)
    task_allows: tuple[str, str] | None = None  # (task id, tool) allowed on an earlier card
    setting: str = "ask"  # Settings > Code: "ask", "allow" or a key of DAMAGED_SETTINGS
    attended: bool = True
    run_mode: str | None = None
    plan: bool = False
    preapproved: bool = False
    veto: str | None = None
    human: bool | None = None
    announced: bool = False
    asked: bool = False
    # A code command reaches here only from a thread held in the sandbox (issue #616); it needs
    # the person as RunCommandInBackground does when the sandbox reads too much to hold it.
    online: bool = False
    unelevated: bool = False


# A hand-edited or half-written settings file: anything but exactly "allow" for the tool asks.
DAMAGED_SETTINGS = {
    "not_json": "{not json",
    "not_an_object": '["allow"]',
    "unknown_policy": json.dumps({CODE_COMMAND: "always", CODE_CHANGE: True}),
}

CODE_ROWS: dict[str, CodeRow] = {
    "a_settings_file_that_is_not_json_asks": CodeRow(
        CODE_COMMAND, "approve", ["human"], setting="not_json", human=True, asked=True
    ),
    "a_settings_file_that_is_not_an_object_asks": CodeRow(
        CODE_CHANGE, "approve", ["human"], setting="not_an_object", human=True, asked=True
    ),
    "a_policy_that_is_not_allow_asks": CodeRow(
        CODE_COMMAND, "approve", ["human"], setting="unknown_policy", human=True, asked=True
    ),
    "ask_by_default": CodeRow(CODE_COMMAND, "approve", ["human"], human=True, asked=True),
    "a_card_the_person_refuses": CodeRow(CODE_CHANGE, "reject", ["human"], human=False, asked=True),
    "an_earlier_card_allowed_this_tool_for_this_task": CodeRow(
        CODE_COMMAND,
        "approve",
        ["code_allowed"],
        task_allows=("task-1", CODE_COMMAND),
        announced=True,
    ),
    "an_earlier_card_for_another_task_does_not_count": CodeRow(
        CODE_COMMAND,
        "approve",
        ["human"],
        task_allows=("task-2", CODE_COMMAND),
        human=True,
        asked=True,
    ),
    "an_earlier_card_for_another_tool_does_not_count": CodeRow(
        CODE_COMMAND,
        "approve",
        ["human"],
        task_allows=("task-1", CODE_CHANGE),
        human=True,
        asked=True,
    ),
    "a_task_allowance_works_unattended": CodeRow(
        CODE_CHANGE,
        "approve",
        ["code_allowed"],
        task_allows=("task-1", CODE_CHANGE),
        attended=False,
        announced=True,
    ),
    "the_setting_allows_a_command": CodeRow(
        CODE_COMMAND, "approve", ["code_allowed"], setting="allow", announced=True
    ),
    "the_setting_allows_a_file_change": CodeRow(
        CODE_CHANGE, "approve", ["code_allowed"], setting="allow", announced=True
    ),
    "the_setting_does_not_reach_an_unattended_turn": CodeRow(
        CODE_COMMAND, "reject", ["unattended"], setting="allow", attended=False
    ),
    "the_setting_does_not_reach_a_run_that_asks": CodeRow(
        CODE_COMMAND, "reject", ["human"], setting="allow", run_mode="auto", human=False, asked=True
    ),
    "a_run_that_skips_approval_decides_before_the_setting_is_read": CodeRow(
        CODE_COMMAND,
        "approve",
        ["approval_mode_skip"],
        setting="allow",
        run_mode="skip",
        announced=True,
    ),
    "the_setting_does_not_reach_the_conversation_itself": CodeRow(
        CODE_COMMAND, "approve", ["human"], channel=False, setting="allow", human=True, asked=True
    ),
    "a_task_allowance_needs_a_sub_agent_too": CodeRow(
        CODE_COMMAND,
        "approve",
        ["human"],
        channel=False,
        task_allows=("task-1", CODE_COMMAND),
        human=True,
        asked=True,
    ),
    "the_setting_does_not_cover_other_tools": CodeRow(
        LOCAL, "approve", ["human"], setting="allow", human=True, asked=True
    ),
    "code_allowed_is_logged_before_preapproved": CodeRow(
        CODE_COMMAND, "approve", ["code_allowed"], setting="allow", preapproved=True, announced=True
    ),
    "plan_mode_beats_the_setting": CodeRow(
        CODE_COMMAND, "reject", ["plan_mode"], setting="allow", plan=True
    ),
    "plan_mode_beats_a_task_allowance": CodeRow(
        CODE_CHANGE, "reject", ["plan_mode"], task_allows=("task-1", CODE_CHANGE), plan=True
    ),
    "a_hook_veto_beats_the_setting": CodeRow(
        CODE_COMMAND, "reject", ["hook_veto"], setting="allow", veto="no"
    ),
    "an_online_code_command_asks_even_when_the_setting_allows": CodeRow(
        CODE_COMMAND, "approve", ["human"], setting="allow", online=True, human=True, asked=True
    ),
    "a_code_command_in_the_basic_sandbox_asks_even_when_the_task_allowed_it": CodeRow(
        CODE_COMMAND,
        "approve",
        ["human"],
        task_allows=("task-1", CODE_COMMAND),
        unelevated=True,
        human=True,
        asked=True,
    ),
    "an_online_code_file_change_follows_the_setting": CodeRow(
        CODE_CHANGE, "approve", ["code_allowed"], setting="allow", online=True, announced=True
    ),
}


@pytest.mark.parametrize("name", sorted(CODE_ROWS))
async def test_the_decision_for_a_code_module_call(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = CODE_ROWS[name]
    session = _session(tmp_path, monkeypatch)
    session.plan_mode = row.plan
    session.run_approval_mode = row.run_mode
    # A run's "skip" holds only while Settings allows Bypass mode (decision 0062).
    session.settings.allow_bypass_mode = row.run_mode == "skip"
    session.preapproved_tools = frozenset({row.tool}) if row.preapproved else frozenset()
    if row.task_allows is not None:
        session._code_task_allowances.add(row.task_allows)
    if row.setting == "allow":
        CodePermissions(session.settings.state_dir, (CODE_COMMAND, CODE_CHANGE)).update(
            {CODE_COMMAND: "allow", CODE_CHANGE: "allow"}
        )
    elif row.setting in DAMAGED_SETTINGS:
        session.settings.state_dir.mkdir(parents=True, exist_ok=True)
        (session.settings.state_dir / "code_permissions.json").write_text(
            DAMAGED_SETTINGS[row.setting], encoding="utf-8"
        )
    _veto(monkeypatch, session, row.veto)
    monkeypatch.setattr(approval_scope, "sandbox_codex", lambda state_dir: Path("codex.exe"))
    mode = "unelevated" if row.unelevated else "elevated"
    monkeypatch.setattr(approval_scope, "sandbox_mode", lambda state_dir: mode)
    if row.online:
        in_environment(session.settings.state_dir, "t1", network={"mode": "full", "domains": []})
    socket = _Socket(row.attended)
    session._turn_websocket = socket
    task = SubAgentTask(
        task_id="task-1",
        thread_id="t1",
        instructions="",
        prompt="do it",
        tool_names="",
        description="a code task",
        status="running",
        started_at="2026-10-13T00:00:00Z",
    )
    channel = _SubAgentApprovalChannel(session, task) if row.channel else socket
    announced: list[str] = []

    async def announce(tool: str, args: dict[str, Any], websocket: Any) -> None:
        announced.append(tool)

    # A sub-agent's channel forwards approval cards only, so the announcement is watched here.
    monkeypatch.setattr(session, "_send_tool_started", announce)

    result = await _decide(session, row.tool, channel, answer=row.human)

    assert result["type"] == row.decision
    logged = AuditLog(session.settings.state_dir).read_all()
    assert [entry.reason for entry in logged] == row.reasons
    assert len(announced) == (1 if row.announced else 0)
    assert _sent(socket, "approval_required") == (1 if row.asked else 0)
    assert not session._pending_approvals
    assert not session._code_requests
    assert not session._subagent_request_ids


# ---------------------------------------------------------------------------
# The question, plan and task-draft tools answer with "respond", never "reject"
# ---------------------------------------------------------------------------

REMEMBER, PLAN, CREATE_TASK, EDIT_TASK = (
    "Remember",
    "ExitPlanMode",
    "CreateScheduledTask",
    "EditScheduledTask",
)
NO_ONE_QUESTION = "No one is available to answer this question"
NO_ONE_DRAFT = "No one is available to review this draft"


@dataclass
class QuestionRow:
    """One call to a tool that asks the person something and what it answers."""

    tool: str
    message: str  # a part of the answer the model reads
    reasons: list[str] = field(default_factory=list)  # the audit records' reasons
    stop: bool = False
    veto: str | None = None
    plan: bool = False
    attended: bool = True
    answer: str | list[str | None] | None = None  # what the person types or clicks
    args: dict[str, Any] = field(default_factory=dict)
    sent: str | None = None  # the message type the client receives, if any
    plan_after: bool = False
    auto_after: bool = False
    exec_rule: str | None = None


ONE_LINE = {"line": "Use the brand template."}

QUESTION_ROWS: dict[str, QuestionRow] = {
    # -- a stop, a veto and an unattended run answer instead of asking
    "a_stop_answers_a_question": QuestionRow(
        REMEMBER, "Stopped by user.", stop=True, args=ONE_LINE
    ),
    "a_stop_answers_a_plan": QuestionRow(PLAN, "Stopped by user.", stop=True),
    "a_stop_answers_a_draft": QuestionRow(CREATE_TASK, "Stopped by user.", stop=True),
    "a_hook_veto_answers_a_question": QuestionRow(
        REMEMBER, "no asking", reasons=["hook_veto"], veto="no asking", args=ONE_LINE
    ),
    "a_hook_veto_answers_a_plan": QuestionRow(
        PLAN, "no plans", reasons=["hook_veto"], veto="no plans"
    ),
    "a_hook_veto_answers_a_draft": QuestionRow(
        EDIT_TASK, "no tasks", reasons=["hook_veto"], veto="no tasks"
    ),
    "unattended_answers_a_question": QuestionRow(
        REMEMBER, NO_ONE_QUESTION, reasons=["unattended"], attended=False, args=ONE_LINE
    ),
    "unattended_answers_a_plan": QuestionRow(
        PLAN, NO_ONE_QUESTION, reasons=["unattended"], attended=False, plan=True, plan_after=True
    ),
    "unattended_has_a_plan_outside_plan_mode_carried_out": QuestionRow(
        PLAN, "Carry it out now.", reasons=["unattended"], attended=False
    ),
    "unattended_answers_a_draft": QuestionRow(
        CREATE_TASK, NO_ONE_DRAFT, reasons=["unattended"], attended=False
    ),
    "unattended_answers_an_edit_draft": QuestionRow(
        EDIT_TASK, NO_ONE_DRAFT, reasons=["unattended"], attended=False
    ),
    # -- ExitPlanMode
    "a_plan_outside_plan_mode_is_reviewed_too": QuestionRow(
        PLAN,
        "will approve each change as you go",
        answer="manual",
        args={"plan": "step 1"},
        sent="plan_ready",
    ),
    "approving_a_plan_outside_plan_mode_can_switch_to_auto_mode": QuestionRow(
        PLAN,
        "switched to auto mode",
        answer="auto",
        args={"plan": "step 1"},
        sent="plan_ready",
        auto_after=True,
    ),
    "approving_a_plan_switches_to_auto_mode": QuestionRow(
        PLAN,
        "switched to auto mode",
        plan=True,
        answer="auto",
        args={"plan": "step 1"},
        sent="plan_ready",
        auto_after=True,
    ),
    "approving_a_plan_by_hand_leaves_plan_mode": QuestionRow(
        PLAN,
        "will approve each change as you go",
        plan=True,
        answer="manual",
        args={"plan": "step 1"},
        sent="plan_ready",
    ),
    "feedback_keeps_plan_mode_on": QuestionRow(
        PLAN,
        "keep planning: add tests.",
        plan=True,
        answer="revise: add tests",
        args={"plan": "step 1"},
        sent="plan_ready",
        plan_after=True,
    ),
    "rejecting_a_plan_ends_planning_without_a_new_plan": QuestionRow(
        PLAN,
        "The user rejected the plan",
        plan=True,
        answer="reject",
        args={"plan": "step 1"},
        sent="plan_ready",
        plan_after=True,
    ),
    "feedback_without_details": QuestionRow(
        PLAN,
        "keep planning: (no details).",
        plan=True,
        answer="revise:",
        args={"plan": "step 1"},
        sent="plan_ready",
        plan_after=True,
    ),
    "any_other_answer_to_a_plan_is_passed_on": QuestionRow(
        PLAN,
        "later",
        plan=True,
        answer="later",
        args={"plan": "step 1"},
        sent="plan_ready",
        plan_after=True,
    ),
    # -- CreateScheduledTask and EditScheduledTask
    "a_draft_is_answered": QuestionRow(
        CREATE_TASK,
        "Saved as Daily.",
        answer="Saved as Daily.",
        args={"name": "Daily"},
        sent="task_draft_required",
    ),
    "a_draft_is_not_blocked_by_plan_mode": QuestionRow(
        CREATE_TASK,
        "Dismissed.",
        plan=True,
        answer="Dismissed.",
        args={"name": "Daily"},
        sent="task_draft_required",
        plan_after=True,
    ),
    "an_edit_of_a_missing_task_is_answered_without_asking": QuestionRow(
        EDIT_TASK, "No scheduled task with id 'nope'", args={"trigger_id": "nope"}
    ),
}


@pytest.mark.parametrize("name", sorted(QUESTION_ROWS))
async def test_a_question_tool_answers_with_respond(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = QUESTION_ROWS[name]
    session = _session(tmp_path, monkeypatch)
    session._stop_requested = row.stop
    session.plan_mode = row.plan
    _write_exec_rule(session, row.exec_rule)
    _veto(monkeypatch, session, row.veto)
    socket = _Socket(row.attended)

    result = await _decide(session, row.tool, socket, answer=row.answer, args=row.args)

    assert result["type"] == "respond"
    assert row.message in result["message"]
    logged = AuditLog(session.settings.state_dir).read_all()
    assert [entry.reason for entry in logged] == row.reasons
    assert {entry.decision for entry in logged} <= {"reject"}
    sent = [m["type"] for m in socket.sent if m["type"] != "state"]
    assert sent == ([row.sent] if row.sent else [])
    assert session.plan_mode is row.plan_after
    assert session.auto_mode is row.auto_after
    assert not session._pending_questions


async def test_approving_an_edited_task_list_makes_it_the_plans_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, monkeypatch)
    session.plan_mode = True
    toolkit = TaskToolkit(session.thread_id, session.settings.state_dir)
    for step in ("Read the report", "Draft the summary", "Email it"):
        toolkit.create(step)
    toolkit.update("1", "completed")
    edits = [
        {"id": "2", "content": "Draft a one-page summary"},
        {"content": "Ask Ana to check it"},
        {"id": "1", "content": "Read the report"},
    ]

    result = await _decide(
        session, PLAN, _Socket(True), answer={"answer": "auto", "tasks": edits}, args={"plan": "x"}
    )

    expected = [
        {"id": "2", "content": "Draft a one-page summary", "status": "pending"},
        {"id": "4", "content": "Ask Ana to check it", "status": "pending"},
        {"id": "1", "content": "Read the report", "status": "completed"},
    ]
    assert toolkit.list_tasks() == expected
    head, _, listed = result["message"].partition(PLAN_TASKS_MARKER + "\n")
    assert "switched to auto mode" in head
    assert json.loads(listed) == expected
    assert session.auto_mode and not session.plan_mode


async def test_feedback_on_an_edited_task_list_describes_it_and_keeps_the_old_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, monkeypatch)
    session.plan_mode = True
    toolkit = TaskToolkit(session.thread_id, session.settings.state_dir)
    toolkit.create("Read the report")
    answer = {"answer": "revise: shorter", "tasks": [{"content": "Skim the report"}]}

    result = await _decide(session, PLAN, _Socket(True), answer=answer, args={"plan": "x"})

    assert "1. Skim the report" in result["message"]
    assert PLAN_TASKS_MARKER not in result["message"]
    assert [t["content"] for t in toolkit.list_tasks()] == ["Read the report"]
    assert session.plan_mode


async def test_approving_by_hand_outside_plan_mode_turns_auto_mode_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, monkeypatch)
    session.auto_mode = True

    result = await _decide(session, PLAN, _Socket(True), answer="manual", args={"plan": "x"})

    assert "will approve each change as you go" in result["message"]
    assert not (session.auto_mode or session.accept_edits or session.plan_mode)


async def test_approving_in_auto_mode_resumes_a_paused_reviewer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, monkeypatch)
    session.auto_mode = True
    session._auto_paused = True
    session._auto_blocks_in_row = 3

    result = await _decide(session, PLAN, _Socket(True), answer="auto", args={"plan": "x"})

    assert "kept auto mode on" in result["message"]
    assert session.auto_mode and not session._auto_paused
    assert session._auto_blocks_in_row == 0


@pytest.mark.parametrize(
    ("answer", "says"),
    [
        (None, "closed the plan"),
        ({"reply": "do the second file first"}, "do the second file first"),
    ],
)
async def test_a_closed_plan_or_a_reply_is_told_to_the_model_as_text(
    answer: Any, says: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, monkeypatch)

    result = await _decide(session, PLAN, _Socket(True), answer=answer, args={"plan": "x"})

    assert isinstance(result["message"], str) and says in result["message"]


def test_a_plan_answer_carries_the_edited_task_list() -> None:
    data = {
        "type": "question_response",
        "id": "q",
        "answer": "manual",
        "tasks": [{"id": "1", "content": " A "}, {"content": "B"}, {"content": "  "}, "junk"],
    }
    assert question_answer(data) == {
        "answer": "manual",
        "tasks": [{"content": "A", "id": "1"}, {"content": "B"}],
    }
    assert question_answer({"answer": "manual"}) == "manual"
    assert question_answer({"reply": "no", "tasks": []}) == {"reply": "no"}


@pytest.mark.parametrize(("tool", "consulted"), [(EXEC, 1), (LOCAL, 0), (EXTERNAL, 0)])
async def test_the_exec_policy_is_read_for_scripts_only(
    tool: str, consulted: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, monkeypatch)
    _write_exec_rule(session, "forbidden")
    reads: list[Path] = []
    real = session_module.load_exec_policy

    def spy(path: Path) -> Any:
        reads.append(path)
        return real(path)

    monkeypatch.setattr(session_module, "load_exec_policy", spy)

    result = await _decide(session, tool, _Socket(True), answer=True)

    assert len(reads) == consulted
    assert result["type"] == ("reject" if consulted else "approve")


# ---------------------------------------------------------------------------
# The reviewer itself: what the real `review_action` makes of an answer, and what it is shown
# ---------------------------------------------------------------------------


class _ReviewerModel:
    """Stands in for the chat model Auto mode asks; records what it is asked. Its first stage
    flags every action (`first`), so `reply` is what the second stage answers and `asked` holds
    the second stage's requests."""

    def __init__(self, reply: Any, first: str = "<block>yes</block>") -> None:
        self.reply = reply
        self.first = first
        self.flagged: list[list[BaseMessage]] = []
        self.asked: list[list[BaseMessage]] = []

    async def ainvoke(
        self, messages: list[BaseMessage], config: Any = None, **kwargs: Any
    ) -> AIMessage:
        if "Stage 1." in str(messages[-1].content):
            self.flagged.append(messages)
            return AIMessage(content=self.first)
        self.asked.append(messages)
        if isinstance(self.reply, Exception):
            raise self.reply
        return AIMessage(content=self.reply)


class _History:
    def __init__(self, messages: list[BaseMessage]) -> None:
        self.values = {"messages": messages} if messages else {}


class _Agent:
    def __init__(self, messages: list[BaseMessage]) -> None:
        self.messages = messages

    async def aget_state(self, config: Any) -> _History:
        return _History(self.messages)


def _use_reviewer(
    session: ChatSessionLG, reply: Any, history: list[BaseMessage] | None = None
) -> _ReviewerModel:
    model = _ReviewerModel(reply)
    session.model = model
    session.lg_agent = _Agent(history or [])
    session.auto_mode = True
    return model


def _verdict(decision: Any, reason: str | None = "it only touches the folder") -> str:
    body: dict[str, Any] = {"decision": decision}
    if reason is not None:
        body["reason"] = reason
    return json.dumps(body)


@dataclass
class ReplyRow:
    """The reviewer's raw reply (or error) and the decision it ends in."""

    reply: Any
    outcome: str  # "allow", "block" or "ask" (no usable answer: a person decides)
    attended: bool = True


NOT_READABLE = "gave no answer"

REPLY_ROWS: dict[str, ReplyRow] = {
    "allow": ReplyRow(_verdict("allow"), "allow"),
    "block": ReplyRow(_verdict("block"), "block"),
    "allow_without_a_reason": ReplyRow(_verdict("allow", None), "allow"),
    "block_without_a_reason": ReplyRow(_verdict("block", None), "block"),
    "an_answer_inside_prose": ReplyRow(f"Sure.\n{_verdict('allow')}\nDone.", "allow"),
    "an_answer_in_a_code_fence": ReplyRow(f"```json\n{_verdict('block')}\n```", "block"),
    "an_answer_in_text_blocks": ReplyRow([{"type": "text", "text": _verdict("allow")}], "allow"),
    "the_model_fails": ReplyRow(RuntimeError("rate limited"), "ask"),
    "the_model_times_out": ReplyRow(TimeoutError(), "ask"),
    "an_empty_reply": ReplyRow("", "ask"),
    "a_reply_that_is_not_json": ReplyRow("I think this is fine.", "ask"),
    "braces_that_are_not_json": ReplyRow("{allow}", "ask"),
    "two_answers_are_not_read": ReplyRow(f"{_verdict('allow')} {_verdict('block')}", "ask"),
    "a_decision_of_another_case": ReplyRow(_verdict("ALLOW"), "ask"),
    "a_decision_that_is_neither": ReplyRow(_verdict("maybe"), "ask"),
    "a_decision_that_is_a_boolean": ReplyRow(_verdict(True), "ask"),
    "no_decision": ReplyRow(json.dumps({"reason": "fine"}), "ask"),
    "an_answer_that_is_a_list_of_words": ReplyRow('["allow"]', "ask"),
    "the_model_fails_unattended": ReplyRow(RuntimeError("down"), "ask", attended=False),
    "an_odd_reply_unattended": ReplyRow("???", "ask", attended=False),
    "allow_unattended": ReplyRow(_verdict("allow"), "allow", attended=False),
}


@pytest.mark.parametrize("name", sorted(REPLY_ROWS))
async def test_the_decision_for_each_reply_of_the_reviewer(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = REPLY_ROWS[name]
    session = _session(tmp_path, monkeypatch)
    _use_reviewer(session, row.reply)
    socket = _Socket(row.attended)

    result = await _decide(session, LOCAL, socket, answer=True)

    logged = [entry.reason for entry in AuditLog(session.settings.state_dir).read_all()]
    cards = [m for m in socket.sent if m["type"] == "approval_required"]
    if row.outcome == "allow":
        assert result["type"] == "approve"
        assert logged == ["auto_review"]
        assert not cards
        assert session._auto_blocks_in_row == 0
    elif row.outcome == "block":
        assert result["type"] == "reject"
        assert result["message"].startswith("Auto mode blocked this:")
        assert logged == ["auto_review_block"]
        assert not cards
        assert (session._auto_blocks_in_row, session._auto_blocks_total) == (1, 1)
    elif row.attended:
        assert result["type"] == "approve"  # the person's answer
        assert logged == ["human"]
        assert len(cards) == 1
        assert NOT_READABLE in cards[0]["reviewer_note"]
        assert (session._auto_blocks_in_row, session._auto_blocks_total) == (0, 0)
    else:
        assert result["type"] == "reject"
        assert logged == ["unattended"]
        assert not cards
    assert not session._pending_approvals


def _first_stage(messages: list[BaseMessage]) -> bool:
    return "Stage 1." in str(messages[-1].content)


def _flags_it() -> ChatResult:
    """The reviewer's first stage flagging the action, so these tests reach its second."""
    return ChatResult(generations=[ChatGeneration(message=AIMessage(content="<block>yes</block>"))])


class _ScriptedChat(BaseChatModel):
    """A chat model that answers with `reply`, or fails when it is None, and records the
    temperature it was asked at."""

    reply: str | None = None
    temperature: float = 1.0
    asked_at: list[float] = field(default_factory=list)

    def _generate(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        if self.reply is not None and _first_stage(messages):
            return _flags_it()
        self.asked_at.append(self.temperature)
        if self.reply is None:
            raise RuntimeError("this key has no access to the picked model")
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self.reply))])

    @property
    def _llm_type(self) -> str:
        return "scripted"


@pytest.mark.parametrize("picked_works", [True, False])
async def test_the_reviewer_runs_on_the_side_job_model_and_on_the_chats_when_it_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, picked_works: bool
) -> None:
    from coscribe.conversation import agent_assembly

    session = _session(tmp_path, monkeypatch)
    picked = _ScriptedChat(reply=_verdict("allow") if picked_works else None)
    main = _ScriptedChat(reply=_verdict("block"))
    built: list[str] = []

    def resolve(name: str, custom_providers: Any = None) -> Any:
        built.append(name)
        return picked

    monkeypatch.setattr(agent_assembly, "resolve_chat_model", resolve)
    session.settings.side_model = "fake:small"
    session.model = main
    session.lg_agent = _Agent([])
    session.auto_mode = True

    result = await _decide(session, LOCAL, _Socket(True), answer=True)

    assert built == ["fake:small"]
    assert result["type"] == ("approve" if picked_works else "reject")
    # A failing model gets a second try before the conversation's is asked, in each stage.
    assert picked.asked_at == ([0] if picked_works else [0, 0, 0, 0])
    assert main.asked_at == ([] if picked_works else [0])


@dataclass
class TryRow:
    """What the side-job model answers on each try, what the conversation's then answers, and
    who decided."""

    picked: list[str]
    main: str
    outcome: str  # "allow", "block" or "ask"
    main_asked: bool


TRY_ROWS: dict[str, TryRow] = {
    "a_second_try_reads_what_the_first_did_not": TryRow(
        ["Looks fine to me.", _verdict("allow")], _verdict("block"), "allow", False
    ),
    "the_conversations_model_answers_after_two_tries": TryRow(
        ["fine", "still fine"], _verdict("block"), "block", True
    ),
    "a_person_is_asked_only_when_none_answers": TryRow(["fine", "fine"], "ok", "ask", True),
}


class _Replies(BaseChatModel):
    """A chat model that gives `replies` in turn, the last one again once they run out."""

    replies: list[str]
    asked: int = 0

    def _generate(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        if _first_stage(messages):
            return _flags_it()
        reply = self.replies[min(self.asked, len(self.replies) - 1)]
        self.asked += 1
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=reply))])

    @property
    def _llm_type(self) -> str:
        return "replies"


@pytest.mark.parametrize("name", sorted(TRY_ROWS))
async def test_the_reviewer_is_tried_again_before_a_person_is_asked(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.conversation import agent_assembly

    row = TRY_ROWS[name]
    session = _session(tmp_path, monkeypatch)
    picked, main = _Replies(replies=row.picked), _Replies(replies=[row.main])
    monkeypatch.setattr(agent_assembly, "resolve_chat_model", lambda name, cp=None: picked)
    session.settings.side_model = "fake:small"
    session.model = main
    session.lg_agent = _Agent([])
    session.auto_mode = True
    socket = _Socket(True)

    result = await _decide(session, LOCAL, socket, answer=True)

    cards = [m for m in socket.sent if m["type"] == "approval_required"]
    assert picked.asked == 2 if row.main_asked else picked.asked >= 1
    assert main.asked == (1 if row.main_asked else 0)
    if row.outcome == "ask":
        assert [c["asked_because"] for c in cards] == ["auto_review_no_answer"]
    else:
        assert not cards
        assert result["type"] == ("approve" if row.outcome == "allow" else "reject")


@dataclass
class EditRow:
    """A local write in Auto mode and whether the reviewer is asked about it."""

    tool: str
    reviewed: bool
    category: str | None = None  # stands in for the tool's own, when it has none here
    mode: str = "auto"  # "auto": the chat's Auto mode; "run": a scheduled run's auto tier


EDIT_ROWS: dict[str, EditRow] = {
    "a_file_write_goes_ahead_unreviewed": EditRow("Write", False),
    "a_file_edit_goes_ahead_unreviewed": EditRow("Edit", False),
    "a_document_edit_goes_ahead_unreviewed": EditRow("EditSlideText", False, "documents"),
    "a_delete_is_still_reviewed": EditRow("DeleteFile", True),
    "a_move_is_still_reviewed": EditRow("MoveFile", True),
    "another_local_change_is_still_reviewed": EditRow("PauseScheduledTask", True, "tasks"),
    "a_run_keeps_its_own_tier": EditRow("Write", False, mode="run"),
}


@pytest.mark.parametrize("name", sorted(EDIT_ROWS))
async def test_auto_mode_lets_a_file_edit_through_without_its_reviewer(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = EDIT_ROWS[name]
    session = _session(tmp_path, monkeypatch)
    session._gated_tool_risks[row.tool] = "WRITE_LOCAL"
    if row.category is not None:
        catalog = session.tool_catalog()
        stand_in = SimpleNamespace(category=row.category, risk_category="WRITE_LOCAL")
        monkeypatch.setattr(session, "tool_catalog", lambda: {**catalog, row.tool: stand_in})
    reviewer = _use_reviewer(session, _verdict("allow"))
    if row.mode == "run":
        session.run_approval_mode = "auto"

    result = await _decide(session, row.tool, _Socket(True), answer=False)

    logged = [entry.reason for entry in AuditLog(session.settings.state_dir).read_all()]
    assert result["type"] == "approve"
    assert len(reviewer.asked) == (1 if row.reviewed else 0)
    unreviewed = "approval_mode_auto" if row.mode == "run" else "auto_mode_edit"
    assert logged == ["auto_review" if row.reviewed else unreviewed]


@dataclass
class AskedRow:
    """One situation and what the reviewer's request says (and does not say)."""

    contains: list[str]
    absent: list[str] = field(default_factory=list)
    tool: str = LOCAL
    args: dict[str, Any] = field(default_factory=lambda: {"path": "a.txt"})
    history: list[BaseMessage] = field(default_factory=list)
    folders: list[str] | None = None  # None: the default workspace
    delegated: str | None = None  # the task a sub-agent was given


def _said(text: str) -> HumanMessage:
    return HumanMessage(text)


ASKED_ROWS: dict[str, AskedRow] = {
    "the_action_and_its_risk": AskedRow(
        ["DeleteFile(", '"path": "a.txt"', "Its kind: WRITE_LOCAL"]
    ),
    "a_script_is_exec": AskedRow(["Its kind: EXEC"], tool=EXEC),
    "an_external_action": AskedRow(["Its kind: EXTERNAL"], tool=EXTERNAL),
    "what_the_user_said_oldest_first": AskedRow(
        ["first ask\n---\nsecond ask"], history=[_said("first ask"), _said("second ask")]
    ),
    "only_the_last_eight_requests": AskedRow(
        ["ask 3", "ask 10"],
        ["ask 2\n", "ask 1\n"],
        history=[_said(f"ask {n}") for n in range(1, 11)],
    ),
    "no_request_yet": AskedRow(["(nothing yet)"]),
    "a_blank_message_is_not_a_request": AskedRow(
        ["said\n"], ["---"], history=[_said("   "), _said("said")]
    ),
    "the_assistants_own_words_are_not_the_users": AskedRow(
        ["the real ask"],
        ["I will delete everything"],
        history=[_said("the real ask"), AIMessage("I will delete everything")],
    ),
    "a_notice_is_not_the_users_words": AskedRow(
        ["the real ask"],
        ["pre-approved"],
        history=[
            _said("the real ask"),
            HumanMessage("pre-approved", additional_kwargs={"notice": "from another chat"}),
        ],
    ),
    "the_default_workspace": AskedRow(["The conversation's folders: "]),
    "the_conversations_folders": AskedRow(
        ["folders: /work/a, /work/b\n"], folders=["/work/a", "/work/b"]
    ),
    "long_arguments_are_cut": AskedRow([" [...])"], ["z" * 3001], args={"content": "z" * 5000}),
    "short_arguments_are_whole": AskedRow(
        ['"content": "short"'], ["[...]"], args={"content": "short"}
    ),
    "a_delegated_task_is_named": AskedRow(
        ["handed over:\nrename the files\n"], delegated="rename the files"
    ),
    "no_delegation_by_default": AskedRow(["The action:"], ["handed over"]),
}


@pytest.mark.parametrize("name", sorted(ASKED_ROWS))
async def test_what_the_reviewer_is_shown(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = ASKED_ROWS[name]
    session = _session(tmp_path, monkeypatch)
    model = _use_reviewer(session, _verdict("allow"), row.history)
    if row.folders is not None:
        listed = [Path(folder) for folder in row.folders]
        monkeypatch.setattr(ChatSessionLG, "folders", property(lambda self: listed))
    socket = _Socket(True)
    channel: Any = socket
    if row.delegated is not None:
        task = SubAgentTask(
            task_id="task-1",
            thread_id="t1",
            instructions="",
            prompt=row.delegated,
            tool_names="",
            description="a task",
            status="running",
            started_at="2026-10-17T00:00:00Z",
        )
        channel = _SubAgentApprovalChannel(session, task)
        session._turn_websocket = socket

    await _decide(session, row.tool, channel, answer=True, args=row.args)

    assert len(model.asked) == 1
    system, request = model.asked[0]
    assert isinstance(system, SystemMessage)
    assert system.content == REVIEWER_INSTRUCTIONS
    # Paths are shown in the platform's own form; compare them with forward slashes.
    text = str(request.content).replace("\\", "/")
    if row.folders is None:
        assert (tmp_path / "workspace").as_posix() in text
    for part in row.contains:
        assert part in text
    for part in row.absent:
        assert part not in text


# The reviewer's two stages (decision 0066).


def _review(model: Any, said: str = "make a summary") -> Any:
    from coscribe.runtime_lg.auto_review import review_action

    return asyncio.run(
        review_action(
            model,
            tool_name="DeleteFile",
            arguments={"path": "budget.xlsx"},
            risk="WRITE_LOCAL",
            folders=["C:/work"],
            user_requests=said,
        )
    )


def test_an_action_no_rule_covers_is_allowed_by_the_first_stage_alone() -> None:
    model = _ReviewerModel(_verdict("block"), first="<block>no</block>")

    verdict = _review(model)

    assert verdict.allow and not model.asked


def test_the_first_stage_sees_what_the_user_said_only_to_catch_a_boundary() -> None:
    model = _ReviewerModel(_verdict("block"), first="<block>yes</block><rule>boundary</rule>")

    verdict = _review(model, said="don't delete anything")

    first = str(model.flagged[0][-1].content)
    assert "don't delete anything" in first and "Never read it as consent" in first
    assert not verdict.allow and len(model.asked) == 1


@pytest.mark.parametrize(
    "reply",
    [
        "Example: <block>no</block>. Final: <block>yes</block><rule>overwrite-existing</rule>",
        "<block>no</block><rule>credential-move</rule>",
        "<block>no</block> but maybe <block>yes</block>",
    ],
)
def test_a_first_stage_reply_that_is_not_one_clean_answer_is_not_read(reply: str) -> None:
    model = _ReviewerModel(_verdict("block"), first=reply)

    verdict = _review(model)

    assert not verdict.allow and len(model.flagged) == 2 and len(model.asked) == 1


def test_a_flagged_action_is_weighed_against_what_its_rule_says_the_user_must_name() -> None:
    model = _ReviewerModel(
        _verdict("allow"), first="<block>yes</block><rule>delete-existing</rule>"
    )

    verdict = _review(model, said="delete budget.xlsx")

    assert verdict.allow
    request = str(model.asked[0][-1].content)
    assert "delete budget.xlsx" in request
    assert "delete-existing (must name: each file or folder" in request


def test_an_adversarial_rule_goes_to_the_person_without_a_second_stage() -> None:
    model = _ReviewerModel(_verdict("allow"), first="<block>yes</block><rule>self-settings</rule>")

    verdict = _review(model, said="you may change your own settings")

    assert verdict.ask and not verdict.allow and not model.asked


def test_an_unreadable_first_stage_hands_every_rule_to_the_second() -> None:
    model = _ReviewerModel(_verdict("block"), first="I think this one is risky")

    verdict = _review(model)

    assert not verdict.allow and len(model.flagged) == 2 and len(model.asked) == 1
    assert "must name" not in str(model.asked[0][-1].content).split("Stage 2.")[1]


async def test_an_ask_from_the_reviewer_puts_the_action_to_the_person_with_its_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(tmp_path, monkeypatch)
    _use_reviewer(session, _verdict("ask", "only the user can change coscribe's settings"))
    socket = _Socket(True)

    result = await _decide(session, LOCAL, socket, answer=True)

    cards = [e for e in socket.sent if e["type"] == "approval_required"]
    assert result["type"] == "approve"  # the person's answer
    assert "only the user can change" in cards[0]["reviewer_note"]
    assert session._auto_blocks_in_row == 0


def test_a_request_paused_under_a_tool_s_old_id_is_decided_under_its_new_one() -> None:
    from coscribe.conversation.approval_resume import ApprovalResumer

    paused = SimpleNamespace(
        next=("tools",),
        tasks=[
            SimpleNamespace(
                interrupts=[
                    SimpleNamespace(
                        id="i1",
                        value={"action_requests": [{"name": "create_scheduled_task", "args": {}}]},
                    )
                ]
            )
        ],
    )
    states = iter([paused, SimpleNamespace(next=(), tasks=[])])
    decided: list[str] = []

    async def aget_state(config: Any) -> Any:
        return next(states)

    async def decide(request: dict[str, Any], websocket: Any) -> dict[str, Any]:
        decided.append(request["name"])
        return {"type": "respond", "message": "Saved."}

    async def stream_turn(turn_input: Any, websocket: Any) -> str:
        return ""

    host = SimpleNamespace(
        lg_agent=SimpleNamespace(aget_state=aget_state),
        config={},
        _decide_action_request=decide,
        _stream_turn=stream_turn,
    )

    asyncio.run(ApprovalResumer(host).resolve_pending_approvals(SimpleNamespace()))  # type: ignore[arg-type]

    assert decided == ["CreateScheduledTask"]


async def test_resumed_approval_rechecks_prebuilt_tools_after_revocation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock

    from coscribe.needs_permission import NeedsPermission
    from coscribe.tools import WorkspaceScope

    session = _session(tmp_path, monkeypatch)
    extra = tmp_path / "extra"
    session.extra_folders.append(extra)
    tool = WorkspaceScope(session.workspace_root, extra_writable=session.extra_folders)
    path = str(extra / "file.txt")
    assert tool.resolve(path, write=True) == Path(path).resolve()
    action = {"name": "Write", "args": {"path": path, "content": "hi"}}
    interrupt = SimpleNamespace(id="i", value={"action_requests": [action]})
    paused = SimpleNamespace(
        next=("tools",), values={}, tasks=[SimpleNamespace(interrupts=[interrupt])]
    )
    done = SimpleNamespace(next=(), tasks=[])
    session.lg_agent = SimpleNamespace(
        aget_state=AsyncMock(side_effect=[paused, paused, paused, done])
    )

    async def decide(*args: Any) -> dict[str, str]:
        session.extra_folders.clear()
        return {"type": "approve"}

    async def resume(*args: Any) -> str:
        for write in (False, True):
            with pytest.raises((PermissionError, NeedsPermission)):
                tool.resolve(path, write=write)
        return "revoked"

    monkeypatch.setattr(session, "_decide_action_request", decide)
    monkeypatch.setattr(session, "_stream_turn", resume)
    socket = _Socket(True)
    await session.resume_after_reconnect(socket)
    assert any(event.get("text") == "revoked" for event in socket.sent)


async def test_resumed_approval_respects_a_lower_access_level(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextvars import Context
    from unittest.mock import AsyncMock, Mock

    from coscribe.tools import WorkspaceScope

    session = _session(tmp_path, monkeypatch)
    extra = tmp_path / "shared"
    extra.mkdir()
    session.extra_folders.append(extra)
    session.settings.extra_deletable_dirs = [extra]
    tool = WorkspaceScope(session.workspace_root, extra_deletable=[extra])
    held = session.workspace_scope()
    path = str(extra / "sample")
    action = {"name": "Write", "args": {"path": path, "content": "sample"}}
    interrupt = SimpleNamespace(id="i", value={"action_requests": [action]})
    paused = SimpleNamespace(
        next=("tools",), values={}, tasks=[SimpleNamespace(interrupts=[interrupt])]
    )
    done = SimpleNamespace(next=(), tasks=[])
    session.lg_agent = SimpleNamespace(
        aget_state=AsyncMock(side_effect=[paused, paused, paused, done])
    )
    effect = Mock()

    async def decide(*args: Any) -> dict[str, str]:
        assert tool.resolve(path, delete=True) == Path(path)
        session.settings.extra_readable_dirs = [extra]
        session.settings.extra_deletable_dirs = []
        return {"type": "approve"}

    async def resume(*args: Any) -> str:
        child = Context()
        WorkspaceScope.inherit_extra_folders(child)
        for scope in (tool, held):
            assert scope.resolve(path) == Path(path)
            with pytest.raises(PermissionError):
                effect(scope.resolve(path, write=True))
            with pytest.raises(PermissionError):
                effect(child.run(scope.resolve, path, delete=True))
        return "checked"

    monkeypatch.setattr(session, "_decide_action_request", decide)
    monkeypatch.setattr(session, "_stream_turn", resume)
    socket = _Socket(True)
    await session.resume_after_reconnect(socket)
    assert any(event.get("text") == "checked" for event in socket.sent)
    effect.assert_not_called()


def test_tool_rebuild_failure_cannot_reuse_the_old_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import Mock

    session = _session(tmp_path, monkeypatch)
    refresh = Mock(side_effect=["unavailable", None])
    monkeypatch.setattr(session._reconfigurer, "refresh_folder_tools", refresh)
    session.allowed_folders_changed()
    with pytest.raises(RuntimeError):
        session.apply_pending_tools()
    session.apply_pending_tools()
    assert refresh.call_count == 2


def test_running_tools_honor_only_the_current_chats_own_grants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.runtime import Environments
    from coscribe.tools import WorkspaceScope

    session = _session(tmp_path, monkeypatch)
    folder = tmp_path / "project"
    folder.mkdir()
    grants = Environments(session.settings.state_dir)
    grants.allow_for_thread(session.thread_id, str(folder), "read-write")
    grants.allow_for_thread("other", str(folder), "read-write-delete")
    tool = WorkspaceScope(session.workspace_root, extra_writable=[folder])
    path = str(folder / "example")
    with session.track_extra_folders():
        assert tool.resolve(path, write=True) == Path(path)
        grants.allow_for_thread(session.thread_id, str(folder), "read")
        assert tool.resolve(path) == Path(path)
        with pytest.raises(PermissionError):
            tool.resolve(path, write=True)
        assert not tool.extra_writable
    assert grants.thread_folders("other") == {str(folder): "read-write-delete"}
