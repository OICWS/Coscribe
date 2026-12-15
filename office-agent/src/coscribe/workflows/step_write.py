"""One person's permission for one bounded step to write one workspace text report."""

from __future__ import annotations

import getpass
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import Settings
from ..runtime import Environments
from ..tools import ScheduledRun, ScheduledTrigger, ScheduledTriggerStore, WorkspaceScope
from ..workflow_spec import AgentStep, parse_workflow
from .agent_step import AgentCall, SavedWrite


def _account() -> str:
    # Coscribe runs locally under one OS account.
    if os.name == "nt":
        return f"{os.environ.get('USERDOMAIN', '')}\\{getpass.getuser()}@{Path.home()}"
    return str(os.geteuid())


def _binding(
    settings: Settings, task: ScheduledTrigger, step: AgentStep, path: str, overwrite: bool
) -> dict[str, Any]:
    env = Environments(settings.state_dir).get(task.environment)
    if not env or step.autonomy != "bounded" or step.irreversible or "Write" in step.tools:
        raise ValueError("Choose a bounded step that still asks before writing.")
    folders = env["folders"]
    root = Path(folders[0] if folders else settings.workspace_root).resolve()
    if not root.is_dir():
        raise ValueError("The workflow workspace is unavailable.")
    scope = WorkspaceScope(root)
    target = scope.resolve(path, write=True)
    if target.suffix.lower() != ".txt" or not target.parent.is_dir():
        raise ValueError("Choose a .txt report in an existing workspace folder.")
    if target.exists() and (not target.is_file() or target.stat().st_nlink != 1):
        raise ValueError("Choose a regular text file.")
    return {
        "account": _account(),
        "task": task.trigger_id,
        "step": step.model_dump(mode="json"),
        "path": str(target),
        "overwrite": overwrite,
        "root": str(root),
        "workspace": task.environment,
        "folders": folders,
        "access": settings.allowed_access(root),
        "allowed": task.permissions.get("folders", []),
    }


def edit_write(
    store: ScheduledTriggerStore,
    settings: Settings,
    task_id: str,
    step_id: str,
    version: int,
    path: str | None,
    overwrite: bool,
) -> None:
    def edit(task: ScheduledTrigger) -> dict[str, Any] | None:
        if path is None:
            return None
        if task.workflow is None or (store.versions.current(task_id) or 1) != version:
            raise ValueError("The workflow changed. Reopen its settings.")
        step = next((s for s in parse_workflow(task.workflow).steps if s.id == step_id), None)
        if not isinstance(step, AgentStep):
            raise ValueError("Choose a saved agent step.")
        binding = _binding(settings, task, step, path, overwrite)
        if path != binding["path"]:
            raise ValueError("The resolved file changed. Check the path again.")
        return {"version": version, "after": datetime.now().isoformat(), "binding": binding}

    store.edit_step_write(task_id, edit)


def write_check(
    store: ScheduledTriggerStore,
    settings: Settings,
    task: ScheduledTrigger,
    run: ScheduledRun,
    workspace: Path,
) -> SavedWrite:
    grant = task.step_write

    def allowed(step: AgentStep, call: AgentCall) -> bool:
        if not grant or call.tool != "Write" or call.risk != "WRITE_LOCAL":
            return False
        path, overwrite = call.args.get("path"), call.args.get("overwrite", True)
        if not isinstance(path, str) or not isinstance(overwrite, bool):
            return False
        try:
            live = store.load(task.trigger_id)
            if live is None or live.step_write != grant or run.started_at <= grant["after"]:
                return False
            if (store.versions.current(task.trigger_id) or 1) != grant["version"]:
                return False
            binding = _binding(settings, live, step, path, overwrite)
            if binding != grant["binding"] or str(workspace.resolve()) != binding["root"]:
                return False
            if run.workspace_id != live.environment:
                return False
            target = Path(binding["path"])
            if overwrite:
                if target.exists():
                    target.read_text(encoding="utf-8")
                store.reserve_report_undo(task.trigger_id, target)
            return True
        except (OSError, RuntimeError, ValueError, KeyError):
            return False

    return allowed
