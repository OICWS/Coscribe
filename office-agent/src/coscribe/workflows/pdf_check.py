"""One explicit, read-only executor for new runs of an exact saved PDF check."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..tools import DocumentToolkit, ScheduledRun, ScheduledTriggerStore, WorkspaceScope
from ..workflow_spec import CheckStep, ToolStep, Workflow, parse_workflow
from .report import run_report
from .scheduled import drive_scheduled
from .step_work import StepContext, StepFailed, StepRecord, now_text, preview, run_check, run_tool


@dataclass(frozen=True)
class PdfCheck:
    path: str
    pages: tuple[int, ...]

    def workflow(self) -> Workflow:
        """A page exists when a single-page Read returns a page header, even for a blank page."""
        if Path(self.path).suffix.lower() != ".pdf" or "{{" in self.path or not self.pages:
            raise ValueError("Choose a literal PDF path and at least one page.")
        steps: list[dict[str, Any]] = []
        for i, page in enumerate(self.pages):
            if type(page) is not int or page < 1:
                raise ValueError("PDF page numbers start at one.")
            key = f"page_{i}"
            steps.append(
                {
                    "id": f"read_{i}",
                    "title": f"Read page {page}",
                    "kind": "tool",
                    "tool": "Read",
                    "save_as": key,
                    "args": {"path": self.path, "start_page": page, "end_page": page},
                }
            )
            steps.append(
                {
                    "id": f"check_{i}",
                    "title": f"Check page {page}",
                    "kind": "check",
                    "conditions": [{"left": {"ref": key}, "op": "not_empty"}],
                }
            )
        return parse_workflow({"version": 1, "steps": steps})

    async def run(
        self, store: ScheduledTriggerStore, trigger_id: str, scope: WorkspaceScope
    ) -> tuple[ScheduledRun, dict[str, Any]]:
        """Admit a fresh manual run. Never accept a checkpoint or a prior run ID."""
        workflow = self.workflow()
        expected = workflow.model_dump(mode="json")
        saved = store.load(trigger_id)
        if saved is None or saved.workflow != expected:
            raise ValueError("This task requires its original executor.")
        trigger, run, _ = store.start_run(trigger_id, "manual")

        async def execute() -> tuple[str, str | None]:
            if trigger.workflow != expected or trigger.environment != saved.environment:
                raise ValueError("The task changed before it could start.")
            toolkit = DocumentToolkit(scope.root, extra_readable=scope.extra_readable)
            ctx = StepContext(
                tools={"Read": toolkit.read_pdf},
                workspace_root=scope.root,
                state_dir=store.state_dir,
                make_model=lambda _: None,
                file_scope=lambda: scope,
            )
            values: dict[str, Any] = {}
            for step in workflow.steps:
                record = StepRecord(step.id, "running", started_at=now_text())
                store.record_step(trigger_id, run.run_id, record.to_dict())
                try:
                    if isinstance(step, ToolStep) and step.save_as:
                        value = await run_tool(step, values, ctx, record.file_activity)
                        values[step.save_as] = value
                        record.output = preview(value)
                    elif isinstance(step, CheckStep):
                        record.checks = run_check(step, values)
                    else:
                        raise ValueError("Unsupported PDF check step.")
                    record.status = "done"
                except Exception as exc:
                    record.status = "failed"
                    record.error = str(exc) or type(exc).__name__
                    if isinstance(exc, StepFailed):
                        record.checks = exc.checks
                record.finished_at = now_text()
                data = record.to_dict()
                if record.file_activity:
                    data["file_activity"] = record.file_activity
                store.record_step(trigger_id, run.run_id, data)
                if record.error:
                    return "failed", f"{step.title}: {record.error}"
            return "completed", None

        result = await drive_scheduled(store, trigger, run, execute)
        if result is None:
            raise ValueError("The task was removed.")
        return result, run_report(workflow, result.steps)
