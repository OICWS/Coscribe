"""Adapt one approval and a literal insertion to a scheduled run's private evidence."""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

from ..tools import ScheduledRun, ScheduledTrigger, ScheduledTriggerStore
from ..tools.office.pdf import ApprovedInsert
from ..workflow_spec import ApprovalStep, ToolStep, Workflow, step_references
from ..workflows import StepContext


def _insertion(workflow: Workflow) -> ToolStep | None:
    match workflow.steps:
        case [
            ApprovalStep(when=[]),
            ToolStep(tool="EditPdf", args={"ops": [{"op": "insert"}]}) as edit,
        ]:
            if workflow.after_failure or step_references(edit):
                return None
            if edit.on_failure and edit.on_failure.then != "stop":
                return None
            return edit
    return None


def _action(trigger: ScheduledTrigger, run: ScheduledRun) -> str:
    binding = [
        trigger.workflow,
        trigger.environment,
        trigger.approval_mode,
        trigger.permissions,
        run.inputs,
        "EditPdf/insert-v1",
        run.thread_id,
        run.workspace_id,
    ]
    return hashlib.sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()


async def approved_insert(
    store: ScheduledTriggerStore,
    trigger: ScheduledTrigger,
    run: ScheduledRun,
    workflow: Workflow,
    ctx: StepContext,
) -> ApprovedInsert | None:
    step = _insertion(workflow)
    if not step and run.pdf_insert is None:
        return None
    # Only one decision and one effect per run. Do not reuse that identity for a
    # second step, an iteration, a different workspace or an edited definition.
    action = _action(trigger, run)
    proof = run.pdf_insert
    if not step or ctx.file_scope is None or (proof is not None and proof.get("action") != action):
        raise ValueError("The task changed. Review the PDF before starting a new run.")
    operation_id = f"{run.thread_id}/{step.id}"
    actor = f"scheduled:{trigger.trigger_id}"
    if proof is None:
        if run.steps:
            raise ValueError("This approval has no PDF revision. Review the files in a new run.")
        proof = {"operation_id": operation_id, "attempt": 1, "action": action, "actor": actor}
    elif proof.get("operation_id") != operation_id:
        raise ValueError("The operation changed. Review the PDF before starting a new run.")
    elif "actor" not in proof and "request" not in proof:
        # Decision 0074 bound the scheduled task through its thread and action digest.
        # Leave the stored record intact until the next authorized write.
        proof = {**proof, "actor": actor}
    elif proof.get("actor") != actor or "request" not in proof:
        raise ValueError("The approval changed. Review the PDF before starting a new run.")

    def active(saved: ScheduledTrigger, current: ScheduledRun) -> bool:
        if (
            current.status != "running"
            or current.pdf_insert != run.pdf_insert
            or _action(saved, current) != action
        ):
            return False
        # An edit checkpoint may predate a later refusal. Only the initial snapshot
        # can be saved without the latest approval, checked under the run lock.
        if current.pdf_insert is not None and not any(
            s["step_id"] == workflow.steps[0].id and s["status"] == "done" for s in current.steps
        ):
            raise ValueError("This PDF insertion needs fresh approval. Start a new run.")
        return True

    def persist(receipt: dict[str, Any]) -> None:
        store.record_evidence(trigger.trigger_id, run.run_id, require=active, pdf_insert=receipt)
        run.pdf_insert = receipt

    edit = ApprovedInsert(ctx.file_scope, step.args, proof, persist)
    if run.pdf_insert is None:
        await asyncio.to_thread(edit.capture)
    # A different recovery plan would need a new approval and operation identity.
    ctx.adds_steps = False
    ctx.tools = {**ctx.tools, "EditPdf": edit.wrap(ctx.tools["EditPdf"])}
    return edit
