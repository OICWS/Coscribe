"""Adapt one approval and a literal insertion to a scheduled run's private evidence."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from ..tools import ScheduledRun, ScheduledTrigger, ScheduledTriggerStore
from ..tools.office.pdf import ApprovedInsert
from ..workflow_spec import ApprovalStep, ToolStep, Workflow, step_references
from ..workflows import RunOutcome, StepContext, WorkflowRun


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


async def drive_insert(
    store: ScheduledTriggerStore,
    trigger: ScheduledTrigger,
    run: ScheduledRun,
    graph: WorkflowRun,
    action: Callable[[WorkflowRun], Awaitable[RunOutcome]],
    approval_step: str,
) -> RunOutcome:
    proof = run.pdf_insert
    assert proof is not None
    pause, decision = proof.get("pause"), proof.get("decision")
    if "renew" in proof:
        outcome = await graph.retry_from(approval_step)
    elif (
        decision
        and not decision["approved"]
        and any(
            step["step_id"] == approval_step and step["status"] == "failed" for step in run.steps
        )
    ):
        raise ValueError("Not approved. Request fresh approval before retrying this PDF edit.")
    elif decision and pause and await graph.checkpoint_id() == pause["checkpoint"]:
        # The approved edit may have started before LangGraph flushed the resume.
        # Continue only the checkpoint at which that exact question was asked.
        outcome = await graph.answer(decision["approved"], decision["note"])
    elif decision and decision["attempt"] == proof["attempt"]:
        raise ValueError("PDF approval expired. Review the files and start a new run.")
    else:
        outcome = await action(graph)
    if outcome.status == "waiting" and outcome.step_id == approval_step:
        pending = {
            **proof,
            "pause": {
                "id": uuid.uuid4().hex,
                "checkpoint": await graph.checkpoint_id(),
                "step": approval_step,
                "renewed": "renew" in proof or pause is not None,
            },
        }
        pending.pop("decision", None)
        pending.pop("renew", None)
        store.record_evidence(
            trigger.trigger_id,
            run.run_id,
            pdf_insert=pending,
            require=lambda _, current: current.status == "running" and current.pdf_insert == proof,
        )
    return outcome


def _check_decision(current: ScheduledRun, action: str, approval_step: str) -> None:
    proof = current.pdf_insert or {}
    if "renew" in proof or "pause" in proof:
        decision = proof.get("decision", {})
        if not (
            decision.get("approved") is True
            and decision["pause_id"] == proof["pause"]["id"]
            and decision["action"] == action
        ):
            raise ValueError("This PDF insertion needs fresh approval. Start a new run.")
    # An edit checkpoint may predate a later refusal. Only the initial snapshot
    # can be saved without the latest approval, checked under the run lock.
    if current.pdf_insert is not None and not any(
        s["step_id"] == approval_step and s["status"] == "done" for s in current.steps
    ):
        raise ValueError("This PDF insertion needs fresh approval. Start a new run.")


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
    action = run.pdf_action(trigger)
    proof = run.pdf_insert
    if (proof and proof.get("revoked")) or ctx.file_scope is None:
        raise ValueError("PDF access was revoked. Start a new run.")
    if not step or (proof is not None and proof.get("action") != action):
        raise ValueError("PDF conflict: the task changed. Review the PDF and start a new run.")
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
        proof = current.pdf_insert or {}
        if proof.get("revoked"):
            raise ValueError("PDF access was revoked. Start a new run.")
        if current.status != "running" or current.pdf_insert != run.pdf_insert:
            raise ValueError("This PDF attempt expired. Start a new run.")
        if current.pdf_action(saved) != action:
            raise ValueError("PDF conflict: the task changed. Start a new run.")
        _check_decision(current, action, workflow.steps[0].id)
        return True

    def persist(receipt: dict[str, Any]) -> None:
        store.record_evidence(trigger.trigger_id, run.run_id, require=active, pdf_insert=receipt)
        run.pdf_insert = receipt

    edit = ApprovedInsert(ctx.file_scope, step.args, proof, persist)
    if run.pdf_insert is None:
        await asyncio.to_thread(edit.capture)
    # A different recovery plan would need a new approval and operation identity.
    ctx.adds_steps = False
    # Nor can the run wait a second time: its one answer belongs to the approval of this edit.
    ctx.can_wait_for_rules = False
    ctx.tools = {**ctx.tools, "EditPdf": edit.wrap(ctx.tools["EditPdf"])}
    return edit
