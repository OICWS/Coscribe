"""A thread's files under the state dir: its title and workspace sidecars, and
which folders a new session opens in. Reads settings and the state dir, nothing
from FastAPI, so it runs without building the app."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from ..config import Settings
from ..conversation import ChatFiles, OfferLog, ThreadModelStore
from ..runtime import Environments
from ..runtime_lg import CheckpointConversations
from ..state_files import write_state
from ..thread_paths import thread_file
from ..tools import (
    SCHEDULED_THREAD_PREFIX,
    MessagingStore,
    ScheduledTriggerStore,
    SpreadsheetToolkit,
    WakeStore,
    WorkspaceScope,
    parse_run_thread_id,
)
from ..workflows import RunState, allowed_to_run


class ThreadFiles:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def title_sidecar_path(self, thread_id: str) -> Path:
        # Per-thread sidecar-file convention (plain text keyed by
        # thread_id under settings.state_dir) shared with
        # workspace_sidecar_path and the skills sidecar -- holds a
        # user-chosen rename, overriding list_threads' default
        # "preview = first human message" title. Unlike the workspace
        # sidecar, this one is never read to configure a live session --
        # it only affects how a thread is displayed in the nav rail's
        # session list.
        return thread_file(self._settings.state_dir, thread_id, ".title")

    def doc_drafts_path(self, thread_id: str) -> Path:
        # Windows filenames ignore case, but two distinct owners must never share drafts.
        owner = hashlib.sha256(thread_id.encode()).hexdigest()
        return thread_file(self._settings.state_dir, owner, ".doc-drafts.sqlite3")

    def workspace_sidecar_path(self, thread_id: str) -> Path:
        return thread_file(self._settings.state_dir, thread_id, ".workspace")

    def write_workspace_sidecar(self, thread_id: str, folders: list[str]) -> None:
        """Keeps a scheduled run's folders; any other conversation's are its environment's."""
        if not thread_id.startswith(SCHEDULED_THREAD_PREFIX):
            return
        if not folders:
            self.workspace_sidecar_path(thread_id).unlink(missing_ok=True)
            return
        write_state(self.workspace_sidecar_path(thread_id), folders)

    def folders_of(self, thread_id: str) -> list[str]:
        """The folders a conversation works in, the main one first; none means the default
        workspace. Its environment's, except a scheduled task's conversations, which keep their
        own in a sidecar."""
        if not thread_id.startswith(SCHEDULED_THREAD_PREFIX):
            return list(Environments(self._settings.state_dir).for_thread(thread_id)["folders"])
        return self._read_sidecar(thread_id)

    def _read_sidecar(self, thread_id: str) -> list[str]:
        sidecar = self.workspace_sidecar_path(thread_id)
        if not sidecar.is_file():
            return []
        text = sidecar.read_text(encoding="utf-8").strip()
        # Threads from before multi-folder conversations hold one bare path.
        if not text.startswith("["):
            return [text] if text else []
        try:
            saved = json.loads(text)
        except json.JSONDecodeError:
            return []
        return [str(folder) for folder in saved if isinstance(folder, str) and folder]

    def legacy_folders(self, thread_id: str) -> list[str]:
        """A conversation's own folders from before environments, for the migration."""
        return self._read_sidecar(thread_id)

    def workspace_folders(self, thread_id: str) -> list[Path]:
        """The folders a conversation works in, the first being its root."""
        folders = [Path(f) for f in self.folders_of(thread_id)]
        return folders or [self._settings.workspace_root]

    def workspace_scope(self, thread_id: str) -> WorkspaceScope:
        """What a conversation may read and write, without starting its session."""
        root, *extra = self.workspace_folders(thread_id)
        return self.scope_of_folders(root, extra, thread_id=thread_id)

    def scope_of_folders(
        self, root: Path, extra: list[Path], *, thread_id: str | None = None
    ) -> WorkspaceScope:
        readable, writable, deletable = self._settings.reach_of(extra)

        def current(folder: Path) -> str | None:
            selected = self.workspace_folders(thread_id)[1:] if thread_id is not None else extra
            return self._settings.selected_access(folder, selected)

        return WorkspaceScope(
            root,
            extra_readable=readable,
            extra_writable=writable,
            extra_deletable=deletable,
            current_access=current if thread_id is not None else None,
        )

    def delete(self, thread_id: str) -> None:
        """Every file that belongs to a thread -- otherwise a new thread later
        reusing the same id would inherit an old task list or workspace/skills
        choice."""
        thread_file(self._settings.state_dir, thread_id, ".tasks.json", quoted=True).unlink(
            missing_ok=True
        )
        self.workspace_sidecar_path(thread_id).unlink(missing_ok=True)
        self.title_sidecar_path(thread_id).unlink(missing_ok=True)
        SpreadsheetToolkit.drafts(self._settings.state_dir, thread_id).db.unlink(missing_ok=True)
        self.doc_drafts_path(thread_id).unlink(missing_ok=True)
        Environments(self._settings.state_dir).forget_thread(thread_id)
        WakeStore(self._settings.state_dir).cancel_for_thread(thread_id)
        MessagingStore(self._settings.state_dir).delete(thread_id)
        OfferLog(self._settings.state_dir).forget(thread_id)
        if record := ChatFiles.record(self._settings.state_dir, thread_id):
            record.forget()

    def copy_for_fork(self, source: str, target: str, title: str) -> None:
        """Keep the tasks, environment, folders and any explicit model choice under a new title."""
        state_dir = self._settings.state_dir
        state_dir.mkdir(parents=True, exist_ok=True)
        tasks = thread_file(state_dir, source, ".tasks.json", quoted=True)
        if tasks.is_file():
            shutil.copyfile(tasks, thread_file(state_dir, target, ".tasks.json", quoted=True))
        models = ThreadModelStore(state_dir)
        if saved := models.get(source):
            models.set(target, *saved)
        environments = Environments(state_dir)
        environments.assign(target, environments.environment_of(source), copy_from=source)
        self.title_sidecar_path(target).write_text(title[:200], encoding="utf-8")

    def run_folders(self, thread_id: str) -> list[str]:
        """A scheduled run's folders: its task's environment's, then the existing ones its
        workflow and the tasks it runs name, or the person allowed while a run waited."""
        parsed = parse_run_thread_id(thread_id)
        store = ScheduledTriggerStore(self._settings.state_dir)
        trigger = store.load(parsed[0]) if parsed else None
        if trigger is None:
            return []
        run = trigger.find_run(parsed[1]) if parsed is not None else None
        workspace = (run.workspace_id if run else None) or trigger.environment
        environment = Environments(self._settings.state_dir).get(workspace)
        own = list(environment["folders"]) if environment else []
        extra = list(trigger.permissions.get("folders", []))
        if trigger.workflow is not None:
            extra = allowed_to_run(trigger, store.calls.tasks(trigger.workflow))["folders"]
        extra = [f for f in dict.fromkeys(extra) if Path(f).is_dir() and f not in own]
        if not extra:
            return own
        return [*(own or [str(self._settings.workspace_root)]), *extra]

    def run_review_folders(self, thread_id: str, root: Path, extra: list[Path]) -> list[Path]:
        """A historical run retains its location, subject to the live workspace grants."""
        parsed = parse_run_thread_id(thread_id)
        if parsed is None:
            return [root, *extra]
        store = ScheduledTriggerStore(self._settings.state_dir)
        trigger = store.load(parsed[0])
        run = trigger.find_run(parsed[1]) if trigger else None
        if trigger is None or run is None or run.workspace_id is None:
            return [root, *extra]
        workspace = Environments(self._settings.state_dir).get(run.workspace_id)
        if workspace is None:
            return []
        own = [Path(folder).resolve() for folder in workspace["folders"]]
        main = own[0] if own else self._settings.workspace_root.resolve()
        if root.resolve() != main and self._settings.allowed_access(root) is None:
            return []
        grants = trigger.permissions.get("folders", [])
        if trigger.workflow is not None:
            grants = allowed_to_run(trigger, store.calls.tasks(trigger.workflow))["folders"]
        allowed = {*own[1:], *(Path(folder).resolve() for folder in grants)}
        return [root, *(folder for folder in extra if folder.resolve() in allowed)]

    def review_scope(self, thread_id: str, scope: WorkspaceScope) -> WorkspaceScope | None:
        if not thread_id.startswith(SCHEDULED_THREAD_PREFIX):
            return scope
        folders = self.run_review_folders(thread_id, scope.root, scope.extra_readable)
        if not folders:
            return None
        return WorkspaceScope(folders[0], extra_readable=folders[1:])

    def _run_generation(self, thread_id: str) -> str | None:
        parsed = parse_run_thread_id(thread_id)
        if parsed is None:
            return None
        trigger = ScheduledTriggerStore(self._settings.state_dir).load(parsed[0])
        run = trigger.find_run(parsed[1]) if trigger else None
        return run.started_at if run and run.thread_id == thread_id else None

    def query_scope(self, thread_id: str) -> WorkspaceScope | None:
        """Re-read grants after fetching the checkpoint. A pause can quote any run input."""
        try:
            root, *extra = self.workspace_folders(thread_id)
            if not root.is_dir():
                return None
            parsed = parse_run_thread_id(thread_id)
            if parsed:
                trigger = ScheduledTriggerStore(self._settings.state_dir).load(parsed[0])
                run = trigger.find_run(parsed[1]) if trigger else None
                allowed = self.run_review_folders(thread_id, root, extra)
                if RunState.review(run, granted=[root, *extra] == allowed) is None:
                    return None
            scope = CheckpointConversations.transcript_scope(self._settings, thread_id, root, extra)
            if scope is not None and thread_id.startswith(SCHEDULED_THREAD_PREFIX):
                scope.preview_generation = lambda owner: (
                    self._run_generation(owner) if owner == thread_id else None
                )
            return scope
        except (OSError, RuntimeError, ValueError):
            return None

    def resolve_folders(self, thread_id: str) -> list[Path]:
        """The folders a session opens in. A scheduled run's come from its task the first time
        it is seen; after that its sidecar (changed by a folder allowed during a run) wins."""
        if not thread_id.startswith(SCHEDULED_THREAD_PREFIX):
            return [Path(folder) for folder in self.folders_of(thread_id)]
        if self.workspace_sidecar_path(thread_id).is_file():
            return [Path(folder) for folder in self._read_sidecar(thread_id)]
        run_folders = self.run_folders(thread_id)
        self.write_workspace_sidecar(thread_id, run_folders)
        return [Path(folder) for folder in run_folders]
