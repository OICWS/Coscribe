"""The person's own blocking rules as a workflow's steps meet them (decision 0103). A saved step
runs without a card and an agent step under its task's setting, so neither reaches the approval
decision in `approvals.py`; what that decision lets no mode skip is asked for here, in its order."""

from __future__ import annotations

from typing import Any, Protocol

from ..config import Settings
from ..runtime_lg import AuditLog, ExecPolicy, record_decision
from ..workflows import Ruling
from .workspace_permissions import FolderVerdict


class RulesHost(Protocol):
    """What the rules read on the session a run belongs to."""

    thread_id: str
    settings: Settings
    _gated_tool_risks: dict[str, str]

    @property
    def _approvals(self) -> _FolderRules: ...

    @property
    def _assembly(self) -> Any: ...

    async def _run_pre_tool_use_hooks(self, name: str, args: dict[str, Any]) -> str | None: ...

    def _load_exec_policy(self) -> ExecPolicy: ...


class _FolderRules(Protocol):
    def folder_rule(self, name: str, args: dict[str, Any]) -> tuple[FolderVerdict, str] | None: ...


class StepRules:
    """`workflows.PersonRules` for a conversation's workflow runs and tests."""

    def __init__(self, host: RulesHost) -> None:
        self._host = host

    async def check(self, tool: str, args: dict[str, Any]) -> Ruling | None:
        if (why := await self._host._run_pre_tool_use_hooks(tool, args)) is not None:
            return Ruling("deny", "hook_veto", why)
        if tool in self._host._gated_tool_risks:
            decision, why = self._host._load_exec_policy().decide_call(tool, args)
            if decision == "forbidden":
                return Ruling("deny", "exec_policy", why or "Forbidden by exec policy.")
        # A tool that only reads meets the rules on the files it opens alone (decision 0106).
        found = self._host._approvals.folder_rule(tool, args)
        if found is None or found[0] == "allow":
            return None
        verb = "deny" if found[0] == "deny" else "ask for"
        message = f"The workspace's settings {verb} this ({found[1]})."
        return Ruling(found[0], "workspace_settings", message)

    def approved(self, tool: str, args: dict[str, Any]) -> None:
        self._host._assembly.read_rules.approve(tool, args)

    def record(self, tool: str, args: dict[str, Any], ruling: Ruling, answer: bool | None) -> None:
        asked = ruling.action == "ask"
        record_decision(
            AuditLog(self._host.settings.state_dir),
            thread_id=self._host.thread_id,
            tool_name=tool,
            arguments=args,
            decision="approve" if answer else "reject",
            reason=ruling.source if not asked else "unattended" if answer is None else "human",
            detail=ruling.message,
            asked_because="workspace_rule" if asked else None,
        )
