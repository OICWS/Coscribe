"""One person's permission for one bounded step to write one workspace report."""

from __future__ import annotations

import ctypes
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..config import Settings
from ..runtime import Environments
from ..tools import ScheduledRun, ScheduledTrigger, ScheduledTriggerStore, WorkspaceScope
from ..workflow_spec import AgentStep, parse_workflow
from .agent_step import AgentCall, SavedWrite

_WRITERS = {
    ".txt": "Write", ".md": "Write", ".csv": "Write",
    ".docx": "WriteDocument", ".xlsx": "WriteCells", ".pptx": "WritePresentation",
}


def _account() -> str:
    # Coscribe runs locally under one OS account.
    if sys.platform == "win32":
        # TokenUser starts with a pointer to the SID. The process token pseudo-handle
        # needs no cleanup. Use a fixed buffer for TOKEN_USER and SECURITY_MAX_SID_SIZE.
        api = ctypes.WinDLL("advapi32", use_last_error=True)
        user = ctypes.create_string_buffer(128)
        size = ctypes.c_ulong()
        if not api.GetTokenInformation(ctypes.c_void_p(-4), 1, user, len(user), ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        sid = ctypes.c_void_p.from_buffer(user)
        return "sid:" + ctypes.string_at(sid, api.GetLengthSid(sid)).hex()
    return str(os.geteuid())


def _binding(
    settings: Settings, task: ScheduledTrigger, step: AgentStep, path: str, overwrite: bool
) -> dict[str, Any]:
    env = Environments(settings.state_dir).get(task.environment)
    if not env or step.autonomy != "bounded" or step.irreversible:
        raise ValueError("Choose a bounded step that still asks before writing.")
    folders = env["folders"]
    root = Path(folders[0] if folders else settings.workspace_root).resolve()
    if not root.is_dir():
        raise ValueError("The workflow workspace is unavailable.")
    scope = WorkspaceScope(root)
    target = scope.resolve(path, write=True)
    writer = _WRITERS.get(target.suffix.lower())
    if not writer or writer in step.tools or not target.parent.is_dir():
        raise ValueError("Choose a supported report in an existing workspace folder.")
    if target.exists() and (not target.is_file() or target.stat().st_nlink != 1):
        raise ValueError("Choose a regular file.")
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
        return {
            "id": uuid4().hex,
            "version": version,
            "after": datetime.now().isoformat(),
            "binding": binding,
        }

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
        if not grant or call.risk != "WRITE_LOCAL":
            return False
        path = call.args.get("path")
        overwrite = call.args.get("overwrite", call.tool != "WriteCells")
        if not isinstance(path, str) or not isinstance(overwrite, bool):
            return False
        try:
            live = store.load(task.trigger_id)
            if (
                live is None
                or live.step_write != grant
                or not run.write_grant
                or run.write_grant != grant["id"]
            ):
                return False
            if (store.versions.current(task.trigger_id) or 1) != grant["version"]:
                return False
            binding = _binding(settings, live, step, path, overwrite)
            if binding != grant["binding"] or str(workspace.resolve()) != binding["root"]:
                return False
            if run.workspace_id != live.environment:
                return False
            target = Path(binding["path"])
            if call.tool != _WRITERS.get(target.suffix.lower()):
                return False
            if target.exists():
                if not overwrite:
                    return False
                if call.tool == "Write":
                    target.read_text(encoding="utf-8")
            store.reserve_report_undo(task.trigger_id, target, overwrite)
            return True
        except (OSError, RuntimeError, ValueError, KeyError):
            return False

    return allowed
