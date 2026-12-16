"""Also run directly in an environment with no LangGraph or checkpoint packages."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from reportlab.pdfgen.canvas import Canvas

from coscribe.tools import DocumentToolkit, ScheduledTriggerStore, WorkspaceScope
from coscribe.tools.bookkeeping import create_trigger
from coscribe.workflows import PdfCheck, StepContext, run_report


async def graph_run(store: ScheduledTriggerStore, key: str, scope: WorkspaceScope) -> None:
    from langgraph.checkpoint.memory import InMemorySaver

    from coscribe.runtime_lg.scheduled_tasks import execute_run

    async def session(_: str) -> Any:
        ctx = StepContext(
            {"Read": DocumentToolkit(scope.root).read_pdf},
            scope.root,
            store.state_dir,
            lambda _: None,
        )
        return SimpleNamespace(
            workspace_scope=lambda: scope,
            workflow_context=lambda _: ctx,
            checkpointer=InMemorySaver(),
        )

    _, run, _ = store.start_run(key, "manual")
    await execute_run(store.state_dir, key, run.run_id, session)


class PdfJobs(unittest.IsolatedAsyncioTestCase):
    async def compare(
        self, pages: tuple[int, ...], stop: bool, expected: str
    ) -> list[dict[str, Any]]:
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source.pdf"
            pdf = Canvas(str(source))
            for text in ("First", "Skipped", "Third"):
                pdf.drawString(30, 40, text)
                pdf.showPage()
            pdf.save()
            original = source.read_bytes()
            check = PdfCheck("input.pdf", pages)
            workflow = check.workflow()
            outcomes = []
            record = ScheduledTriggerStore.record_step

            owner_task = asyncio.current_task()
            assert owner_task is not None

            def record_step(owner: ScheduledTriggerStore, tid: str, rid: str, data: Any) -> None:
                record(owner, tid, rid, data)
                if stop and data["step_id"] == "read_1" and data["status"] == "running":
                    owner_task.cancel()

            for graph in (False, True) if find_spec("langgraph") else (False,):
                root = Path(folder) / ("graph" if graph else "direct")
                root.mkdir()
                path = root / check.path
                path.write_bytes(original)
                store = ScheduledTriggerStore(root / "state")
                scope = WorkspaceScope(root)
                key = create_trigger(
                    store,
                    name="Check pages",
                    kind="daily",
                    at="09:00",
                    prompt="",
                    workflow=workflow.model_dump(mode="json"),
                ).trigger_id
                with patch.object(ScheduledTriggerStore, "record_step", record_step):
                    try:
                        if graph:
                            await graph_run(store, key, scope)
                        else:
                            result, report = await check.run(store, key, scope)
                            self.assertEqual(report, run_report(workflow, result.steps))
                    except asyncio.CancelledError:
                        self.assertTrue(stop)
                    else:
                        self.assertFalse(stop)
                task = ScheduledTriggerStore(store.state_dir).load(key)
                assert task is not None
                (run,) = task.runs
                self.assertEqual(run.status, expected, run.error)
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(len(run.steps), 3 if stop else 4)
                self.assertIn("First", run.steps[0]["output"])
                steps = [
                    {
                        k: v
                        for k, v in step.items()
                        if k not in ("started_at", "finished_at", "file_activity")
                    }
                    for step in run.steps
                ]
                activity = [
                    (f["action"], Path(f["path"]).name)
                    for s in run.steps
                    for f in s.get("file_activity", [])
                ]
                outcomes.append(
                    (run.status, run.error, steps, activity, run_report(workflow, steps))
                )
            if find_spec("langgraph"):
                self.assertEqual(outcomes[0], outcomes[1])

            return steps

    async def test_selected_pages(self) -> None:
        steps = await self.compare((1, 3), False, "completed")
        self.assertIn("Third", steps[2]["output"])
        self.assertTrue(steps[3]["checks"][0]["held"])

    async def test_interrupted_after_first_page(self) -> None:
        steps = await self.compare((1, 3), True, "stopped")
        self.assertEqual(steps[-1]["status"], "running")

    async def test_missing_page(self) -> None:
        steps = await self.compare((1, 4), False, "failed")
        assert steps[-1]["checks"][0]["held"] is False


if __name__ == "__main__":
    unittest.main()
