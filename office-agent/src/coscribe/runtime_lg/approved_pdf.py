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
    if len(workflow.steps) != 2 or workflow.after_failure:
        return None
    approval, edit = workflow.steps
    if not isinstance(approval, ApprovalStep) or approval.when:
        return None
    if not isinstance(edit, ToolStep) or edit.tool != "EditPdf" or step_references(edit):
        return None
    if edit.on_failure and edit.on_failure.then != "stop":
        return None
    ops = edit.args.get("ops")
    if (
        isinstance(ops, list)
        and len(ops) == 1
        and isinstance(ops[0], dict)
        and ops[0].get("op") == "insert"
    ):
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
    if not step or ctx.file_scope is None or (proof and proof["action"] != action):
        raise ValueError("The task changed since the PDF was reviewed. Start a new run.")
    if proof is None:
        if run.steps:
            raise ValueError("This approval has no PDF revision. Review the files in a new run.")
        proof = {"operation_id": f"{run.thread_id}/{step.id}", "attempt": 1, "action": action}

    def active(saved: ScheduledTrigger, current: ScheduledRun) -> bool:
        return (
            current.status == "running"
            and current.pdf_insert == run.pdf_insert
            and _action(saved, current) == action
        )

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
