"""Read the same checkpoints as the scheduled runner without driving the graph."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from coscribe.workflows import RunState

from .test_workflow_pauses import Run, _ask, _write


@pytest.mark.parametrize("kind", ["ask", "wait"])
async def test_read_matches_the_first_workflow_interrupt(tmp_path: Path, kind: str) -> None:
    wait = {"id": "w", "kind": "wait", "title": "Wait", "until": "duration", "minutes": 30}
    step = _ask() if kind == "ask" else wait
    r = Run(tmp_path, [step, _write("later")], inputs=[{"name": "who"}])
    await r.run.start({"who": "Lee"})
    snapshot = await r.run._compiled.aget_state(r.run.config)
    records = list(r.records)

    # The former WorkflowRun._outcome and scheduled runner read the first question.
    question = next(i.value for task in snapshot.tasks for i in task.interrupts)
    expected = "waiting" if question["pause"]["kind"] == "wait" else "needs_approval"
    state = RunState.from_checkpoint(snapshot)
    assert (state.status, state.waiting) == (expected, question)
    assert r.records == records
    assert not r.written


@pytest.mark.parametrize("pending", [False, True])
async def test_prompt_turn_only_checks_for_an_interrupt(pending: bool) -> None:
    interrupts = [SimpleNamespace(value="opaque")] if pending else []
    snapshot = SimpleNamespace(tasks=[SimpleNamespace(interrupts=interrupts)])
    reader = AsyncMock(return_value=snapshot)
    config = {"configurable": {"thread_id": "t"}}
    state = await RunState.after_turn(SimpleNamespace(aget_state=reader), config)
    expected = "needs_approval" if any(t.interrupts for t in snapshot.tasks) else "completed"
    assert state.status == expected
    reader.assert_awaited_once_with(config)


async def test_checkpoint_error_is_not_a_completed_run() -> None:
    reader = AsyncMock(side_effect=OSError("cannot read checkpoint"))
    with pytest.raises(OSError, match="cannot read checkpoint"):
        await RunState.after_turn(SimpleNamespace(aget_state=reader), {})
