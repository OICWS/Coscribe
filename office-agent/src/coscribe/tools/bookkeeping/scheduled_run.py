"""One run of a scheduled task: what started it, how it went and what it left (the store
that keeps runs is `scheduled_tasks.py`)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Every run's conversation is keyed off this prefix (see run_thread_id); the thread list filters
# by it so a run shows under Scheduled only, never in the chat sidebar.
SCHEDULED_THREAD_PREFIX = "scheduled-"


def run_thread_id(trigger_id: str, run_id: str) -> str:
    return f"{SCHEDULED_THREAD_PREFIX}{trigger_id}-{run_id}"


def parse_run_thread_id(thread_id: str) -> tuple[str, str] | None:
    """(trigger_id, run_id) for a run's own thread, None for anything else
    -- including a pre-per-run trigger's single shared thread
    ("scheduled-<trigger_id>", no run part)."""
    if not thread_id.startswith(SCHEDULED_THREAD_PREFIX):
        return None
    # rpartition: a run_id never contains "-", a trigger_id might.
    trigger_id, sep, run_id = thread_id[len(SCHEDULED_THREAD_PREFIX) :].rpartition("-")
    if not sep or not trigger_id or not run_id:
        return None
    return trigger_id, run_id


@dataclass
class ScheduledRun:
    """One execution of a trigger, in its own fresh conversation -- never
    the thread the task was created from, and never a previous run's, so
    history doesn't pile up run after run (continuity comes from the
    task's notes instead)."""

    run_id: str
    thread_id: str
    started_at: str
    # "manual" (Run now) | "scheduled" | "file" (a new file in its folder) | "connector" (a new
    # item in a connector's answer, decision 0039)
    source: str
    status: str = "running"  # one of RUN_STATUSES
    finished_at: str | None = None
    error: str | None = None
    # A workflow run's per-step records (workflows/engine.py's StepRecord),
    # in the order the steps first ran, and the inputs it was given.
    steps: list[dict[str, Any]] = field(default_factory=list)
    inputs: dict[str, Any] | None = None
    # Where a browser workflow run failed: a page_screenshot file name and
    # the page's text, for the person and the assistant looking into it.
    screenshot: str | None = None
    page: str | None = None
    # What a completed run wrote ({"path", "size", "rows"?, "columns"?}),
    # and the conversation looking into a failed one.
    files: list[dict[str, Any]] = field(default_factory=list)
    investigation: str | None = None
    # The sites a workflow run opened, as hosts.
    sites: list[str] = field(default_factory=list)
    queued: bool = False  # waiting for the browser, which one run uses at a time
    # A run a check ended with nothing to do (decision 0034): how many such runs in a row this
    # record stands for, since only the latest of a row is kept; 0 for any other run.
    quiet: int = 0
    # The versions of its task it ran (decision 0035), and per run-task step ("<step>" or
    # "<step>/<its step>"): {"task", "name", "version", "workflow"} of the task it ran.
    versions: list[int] = field(default_factory=list)
    called: dict[str, Any] = field(default_factory=dict)
    # What started a "connector" run: {"connector", "tool", "key", "item"}.
    event: dict[str, Any] | None = None
    # The tokens a person let this run's models use, past its own cap (decision 0043).
    token_cap: int | None = None
    workspace_id: str | None = None
    file_inputs: list[str] | None = None
    pdf_insert: dict[str, Any] | None = None

    def keep_step(self, record: dict[str, Any]) -> None:
        key = record.get("step_id"), record.get("iteration") or []
        for index, previous in enumerate(self.steps):
            if (previous.get("step_id"), previous.get("iteration") or []) != key:
                continue
            # A retry changes the step's status without undoing files a prior attempt wrote.
            files = [*previous.get("file_activity", []), *record.get("file_activity", [])]
            if files:
                unique = {(entry["path"], entry["action"]): entry for entry in files}
                record = {**record, "file_activity": list(unique.values())}
            self.steps[index] = record
            return
        self.steps.append(record)

    def reopen(self) -> None:
        if self.status == "running":
            raise ValueError("This run is still going")
        if self.pdf_insert:
            self.pdf_insert["attempt"] += 1
        self.status = "running"
        self.error = None
        self.finished_at = None
        self.queued = False
        self.screenshot = None
        self.page = None
        self.files = []

    def _public_approval(self, private: bool) -> dict[str, Any]:
        proof = self.pdf_insert
        if private or not proof or "pause" not in proof:
            return {}
        return {
            "pdf_approval": {
                "pause_id": proof["pause"]["id"],
                "approved": proof.get("decision", {}).get("approved"),
            }
        }

    def to_dict(self, *, private: bool = False) -> dict[str, Any]:
        if not private and self.pdf_insert and self.pdf_insert.get("revoked"):
            return ScheduledRun(
                self.run_id,
                self.thread_id,
                self.started_at,
                self.source,
                status=self.status,
                finished_at=self.finished_at,
                error="PDF access was revoked. Start a new run.",
            ).to_dict()
        return {
            "run_id": self.run_id,
            "thread_id": self.thread_id,
            "started_at": self.started_at,
            "source": self.source,
            "status": self.status,
            "finished_at": self.finished_at,
            "error": self.error,
            "steps": self.steps,
            "inputs": self.inputs,
            "screenshot": self.screenshot,
            "page": self.page,
            "files": self.files,
            "investigation": self.investigation,
            "sites": self.sites,
            "queued": self.queued,
            "quiet": self.quiet,
            "versions": self.versions,
            "called": self.called,
            "event": self.event,
            "token_cap": self.token_cap,
            "workspace_id": self.workspace_id,
            "file_inputs": self.file_inputs,
            **({"pdf_insert": self.pdf_insert} if private and self.pdf_insert else {}),
            **self._public_approval(private),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScheduledRun:
        return cls(
            run_id=data["run_id"],
            thread_id=data["thread_id"],
            started_at=data["started_at"],
            source=data.get("source", "scheduled"),
            status=data.get("status", "completed"),
            finished_at=data.get("finished_at"),
            error=data.get("error"),
            steps=data.get("steps") or [],
            inputs=data.get("inputs"),
            screenshot=data.get("screenshot"),
            page=data.get("page"),
            files=data.get("files") or [],
            investigation=data.get("investigation"),
            sites=list(data.get("sites") or []),
            queued=bool(data.get("queued", False)),
            quiet=int(data.get("quiet") or 0),
            versions=[int(v) for v in data.get("versions") or []],
            called=dict(data.get("called") or {}),
            event=data.get("event"),
            token_cap=data.get("token_cap"),
            workspace_id=data.get("workspace_id"),
            file_inputs=data.get("file_inputs"),
            pdf_insert=data.get("pdf_insert"),
        )


def retain_runs(
    runs: list[ScheduledRun], limit: int
) -> tuple[list[ScheduledRun], list[ScheduledRun]]:
    """Keep only the latest of each row of quiet runs, counting the ones it stands for: a task
    that checks every few minutes would otherwise bury its real runs."""
    kept: list[ScheduledRun] = []
    dropped: list[ScheduledRun] = []
    for run in runs:
        if kept and kept[-1].quiet and run.quiet and run.status == kept[-1].status == "completed":
            run.quiet += kept[-1].quiet
            dropped.append(kept.pop())
        kept.append(run)
    # A person can still stop a running task or resume a paused one from its record.
    excess = max(0, len(kept) - limit)
    finished = [r for r in kept if r.status in ("completed", "failed", "stopped")][:excess]
    removed_ids = {r.run_id for r in finished}
    return [r for r in kept if r.run_id not in removed_ids], [*dropped, *finished]
