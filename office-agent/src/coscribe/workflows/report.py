"""A workflow run's report (decision 0030): what was done and what wasn't, what an agent decided
on its own, which steps were healed while running (decision 0030), which steps that can't be
taken back ran, which failures didn't stop it (decision 0032), and what the agents used -- read
from the run's step records, so a person trusts a run by its result, not by watching every
step."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..workflow_spec import (
    LoopStep,
    ParallelStep,
    RememberStep,
    Step,
    Workflow,
    parse_workflow,
    walk,
)
from .remember_steps import NOTHING_TO_DO

NO_ANSWER = "No one answered: went on with the defaults"


def _seconds(started: str | None, finished: str | None) -> float | None:
    if not started or not finished:
        return None
    try:
        return round(
            (datetime.fromisoformat(finished) - datetime.fromisoformat(started)).total_seconds(), 1
        )
    except ValueError:
        return None


def _every_step(workflow: Workflow, called: dict[str, Any]) -> dict[str, Step]:
    """Each step by the id its records carry: a called task's as `<step>/<its step>` (decision
    0035), from the definition the run recorded."""
    steps = {placed.step.id: placed.step for placed in walk(workflow.every_step())}
    for path, info in called.items():
        try:
            inner = parse_workflow(info.get("workflow"))
        except ValueError:
            continue
        steps |= {f"{path}/{p.step.id}": p.step for p in walk(inner.every_step())}
    return steps


def _lane_first(steps: dict[str, Step], not_done: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What wasn't done, without a parallel step whose lane step is listed for the same reason
    (decision 0036)."""
    listed = {entry["step_id"] for entry in not_done}

    def shown(entry: dict[str, Any]) -> bool:
        step = steps.get(entry["step_id"])
        if not isinstance(step, ParallelStep):
            return True
        return not any(p.step.id in listed for lane in step.lanes for p in walk(lane.steps))

    return [entry for entry in not_done if shown(entry)]


def _added(
    records: list[dict[str, Any]], steps: dict[str, Step]
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """The steps the run added (decision 0042), from the record of the step they were added for,
    and their titles by the ids their own records carry."""
    added: list[dict[str, Any]] = []
    titles: dict[str, str] = {}
    for record in records:
        plan = (record.get("agent") or {}).get("added")
        if not isinstance(plan, dict):
            continue
        step_id = str(record.get("step_id") or "")
        planned = [s for s in plan.get("steps") or [] if isinstance(s, dict)]
        titles |= {f"{step_id}/added/{s.get('id')}": str(s.get("title") or "") for s in planned}
        named = steps[step_id].title if step_id in steps else step_id
        added.append({"step_id": step_id, "title": named, "iteration": record.get("iteration")
                      or [], "why": plan.get("why") or "", "steps": planned})  # fmt: skip
    return added, titles | {step_id: step.title for step_id, step in steps.items()}


def _tasks_ran(called: dict[str, Any], records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The tasks the run's steps ran, each with the version it ran and how its step ended."""
    status = {str(r.get("step_id")): r.get("status") for r in records}
    return [{"step_id": path, "task": info.get("task"), "name": info.get("name"),
             "version": info.get("version"), "status": status.get(path)}
            for path, info in called.items()]  # fmt: skip


def run_report(
    workflow: Workflow,
    records: list[dict[str, Any]],
    started_at: str | None = None,
    finished_at: str | None = None,
    called: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """{"autonomy", "loops": [{"step_id", "title", "done", "total", "skipped"}],
    "not_done": [{"step_id", "title", "iteration", "status", "error"}],
    "assumed": [{"step_id", "title", "iteration", "values"}], "unanswered": [{"step_id",
    "title", "iteration"}], "healed": [{"step_id", "title", "iteration", "error", "did"}],
    "irreversible": [{"step_id", "title", "iteration"}], "recovered": [{"step_id", "title",
    "iteration", "how", "error"}], "added": [{"step_id", "title", "iteration", "why", "steps"}],
    "retried": [{"step_id", "title", "iteration", "attempts", "worked"}],
    "after_failure": [{"step_id", "title", "status", "error"}],
    "remembered": [{"step_id", "title", "name", "label", "value"}],
    "ended": {"step_id", "title"} | None,
    "tasks": [{"step_id", "task", "name", "version", "status"}],
    "tool_calls", "tokens", "cached_tokens", "seconds"}. A loop's `done` counts the items that
    worked. A step that was removed from the workflow after the run keeps its id as title."""
    steps = _every_step(workflow, called or {})
    after = {placed.step.id for placed in walk(workflow.after_failure)}
    added, titles = _added(records, steps)

    def title(step_id: str) -> str:
        return titles.get(step_id, step_id)

    loops, not_done, assumed, healed, irreversible = [], [], [], [], []
    # `unanswered`: ask steps no one answered in time, which went on with defaults (decision 0033).
    unanswered, recovered, retried, after_failure = [], [], [], []
    # What the run keeps for the next one, kept only if it finished, and the check that ended it
    # with nothing to do (decision 0034).
    remembered: list[dict[str, Any]] = []
    labels = {entry.name: entry.label for entry in workflow.memory}
    ended: dict[str, Any] | None = None
    tool_calls = tokens = cached = 0
    for record in records:
        step_id = str(record.get("step_id") or "")
        step = steps.get(step_id)
        status = record.get("status")
        where = {
            "step_id": step_id,
            "title": title(step_id),
            "iteration": record.get("iteration") or [],
        }
        output = record.get("output")
        if isinstance(step, LoopStep) and isinstance(output, dict) and "total" in output:
            # The loop counts the items it went through; the report, the ones that worked.
            skipped = len(output.get("skipped") or [])
            done = output.get("done", 0) - skipped
            loops.append({"step_id": step_id, "title": title(step_id), "done": done,
                          "total": output["total"], "skipped": skipped})  # fmt: skip
        if record.get("recovered"):
            recovered.append({**where, "how": record["recovered"], "error": record.get("error")})
        elif step_id in after and status in ("done", "failed"):
            after_failure.append({**where, "status": status, "error": record.get("error")})
        elif status in ("failed", "waiting"):
            not_done.append({**where, "status": status, "error": record.get("error")})
        if int(record.get("attempts") or 1) > 1 and status in ("done", "failed"):
            retried.append({**where, "attempts": record["attempts"], "worked": status == "done"})
        # Marked steps are decision 0029's; a workflow from before it has none.
        if status == "done" and getattr(step, "irreversible", False):
            irreversible.append(where)
        if status == "done" and record.get("note") == NO_ANSWER:
            unanswered.append(where)
        if status == "done" and record.get("note") == NOTHING_TO_DO:
            ended = {"step_id": step_id, "title": title(step_id)}
        if status == "done" and isinstance(step, RememberStep) and isinstance(output, dict):
            remembered.append({"step_id": step_id, "title": title(step_id), "name": step.name,
                               "label": labels.get(step.name) or step.name,
                               "value": output.get("value")})  # fmt: skip
        agent = record.get("agent")
        if isinstance(agent, dict):
            tool_calls += int(agent.get("tool_calls") or 0)
            tokens += int(agent.get("tokens") or 0)
            cached += int(agent.get("cached_tokens") or 0)
            if agent.get("assumed"):
                assumed.append({**where, "values": list(agent["assumed"])})
            if isinstance(agent.get("healed"), dict):
                healed.append({**where, **agent["healed"]})
    return {
        "autonomy": workflow.effective_autonomy(),
        "loops": loops,
        "not_done": _lane_first(steps, not_done),
        "assumed": assumed,
        "unanswered": unanswered,
        "healed": healed,
        "irreversible": irreversible,
        "recovered": recovered,
        "added": added,
        "retried": retried,
        "after_failure": after_failure,
        "remembered": remembered,
        "ended": ended,
        "tasks": _tasks_ran(called or {}, records),
        "tool_calls": tool_calls,
        "tokens": tokens,
        "cached_tokens": cached,
        "seconds": _seconds(started_at, finished_at),
    }
