"""A scheduled task's saved definition, permissions and run history."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ...browser_viewport import BrowserViewport
from ...runtime import DEFAULT_ENVIRONMENT
from ...workflow_spec import current_shape
from .schedule_rule import ScheduleRule
from .scheduled_run import ScheduledRun

DEFAULT_MAX_STEPS = 150


@dataclass
class ScheduledTrigger:
    trigger_id: str
    name: str
    schedule: ScheduleRule
    enabled: bool
    created_at: str
    next_run_at: str | None  # None once a "once" trigger fired, and always for "manual"
    prompt: str = ""
    last_run_at: str | None = None
    last_run_status: str | None = None  # "completed" | "failed" | "stopped"
    # "provider:model"; None is the app's configured default model.
    model: str | None = None
    # One of VALID_APPROVAL_MODES; "manual", how triggers saved before it ran, keeps theirs.
    approval_mode: str = "manual"
    # The most model calls one run of `prompt` makes: nobody is watching to stop it.
    max_steps: int = DEFAULT_MAX_STEPS
    notes_enabled: bool = True
    runs: list[ScheduledRun] = field(default_factory=list)  # oldest first
    # A workflow_spec Workflow as JSON: a run executes it instead of handing over `prompt`.
    workflow: dict[str, Any] | None = None
    # The environment a run works in: its folders, network, secrets and what may run.
    environment: str = DEFAULT_ENVIRONMENT
    # A task's folder from before environments, until the startup migration moves it into one.
    legacy_workspace: str | None = None
    # The conversation drafts saved into this task, so a conversation can show one as saved.
    drafts: list[str] = field(default_factory=list)
    # The conversation the task was saved from, if any.
    source_thread: str | None = None
    # After a failed run, open a conversation that looks into it.
    auto_investigate: bool = False
    # What a run was allowed while it waited, beyond what its steps name: {"folders", "sites"}.
    permissions: dict[str, list[str]] = field(default_factory=dict)

    # Private to this installation. Copied workflows and model-authored drafts carry no consent.
    step_write: dict[str, Any] | None = None
    # Missing in legacy tasks. Never upgrade those by merely reading or saving them.
    browser_viewport: BrowserViewport | None = None

    @staticmethod
    def tier(approval_mode: str, allow_bypass: bool) -> str:
        """ "skip" holds only while Settings allows Bypass mode, else "auto" (decision 0062)."""
        return "auto" if approval_mode == "skip" and not allow_bypass else approval_mode

    def to_dict(self, *, private: bool = False) -> dict[str, Any]:
        return {
            "trigger_id": self.trigger_id,
            "name": self.name,
            "schedule": self.schedule.to_dict(),
            "enabled": self.enabled,
            "created_at": self.created_at,
            "next_run_at": self.next_run_at,
            "prompt": self.prompt,
            "last_run_at": self.last_run_at,
            "last_run_status": self.last_run_status,
            "model": self.model,
            "approval_mode": self.approval_mode,
            "max_steps": self.max_steps,
            "notes_enabled": self.notes_enabled,
            "runs": [run.to_dict(private=private) for run in self.runs],
            "workflow": self.workflow,
            "environment": self.environment,
            **(
                {"browser_viewport": self.browser_viewport.model_dump()}
                if self.browser_viewport else {}
            ),
            **({"workspace": self.legacy_workspace} if self.legacy_workspace else {}),
            "drafts": self.drafts,
            "source_thread": self.source_thread,
            "auto_investigate": self.auto_investigate,
            "permissions": self.permissions,
            **({"step_write": self.step_write} if private and self.step_write else {}),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScheduledTrigger:
        runs = [ScheduledRun.from_dict(r) for r in data.get("runs", [])]
        if "runs" not in data and data.get("last_run_at") and data.get("thread_id"):
            # A trigger from before per-run conversations ran in one shared thread: one run
            # keeps its history reachable.
            runs = [
                ScheduledRun(
                    run_id="earlier",
                    thread_id=data["thread_id"],
                    started_at=data["last_run_at"],
                    source="scheduled",
                    status=data.get("last_run_status") or "completed",
                    finished_at=data["last_run_at"],
                )
            ]
        return cls(
            trigger_id=data["trigger_id"],
            name=data["name"],
            schedule=ScheduleRule.from_dict(data["schedule"]),
            enabled=data["enabled"],
            created_at=data["created_at"],
            next_run_at=data.get("next_run_at"),
            prompt=data.get("prompt") or "",
            last_run_at=data.get("last_run_at"),
            last_run_status=data.get("last_run_status"),
            model=data.get("model"),
            approval_mode=data.get("approval_mode", "manual"),
            max_steps=data.get("max_steps") or DEFAULT_MAX_STEPS,
            notes_enabled=data.get("notes_enabled", True),
            runs=runs,
            workflow=current_shape(data.get("workflow")),
            environment=data.get("environment") or DEFAULT_ENVIRONMENT,
            browser_viewport=BrowserViewport.read(data.get("browser_viewport")),
            legacy_workspace=data.get("workspace"),
            drafts=list(data.get("drafts") or []),
            source_thread=data.get("source_thread"),
            auto_investigate=bool(data.get("auto_investigate", False)),
            step_write=data.get("step_write"),
            permissions={
                str(kind): [str(item) for item in items]
                for kind, items in (data.get("permissions") or {}).items()
            },
        )

    def find_run(self, run_id: str) -> ScheduledRun | None:
        return next((run for run in self.runs if run.run_id == run_id), None)
