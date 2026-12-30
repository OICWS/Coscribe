"""The person's own rules on a workflow's steps (decision 0103): a rule that denies stops the
step and says why, one that asks waits for the person as an approval step does, and where no one
can be asked the step stops instead of running."""

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langgraph.checkpoint.memory import InMemorySaver

from coscribe.needs_permission import NeedsPermission
from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore, create_trigger
from coscribe.workflow_spec import parse_workflow
from coscribe.workflows import (
    Ruling,
    StepContext,
    StepRecord,
    TaskSource,
    WorkflowRun,
    run_test,
)

from .test_workflow_agent_runner import Env, _agent, _calls, _says

DENY = Ruling("deny", "workspace_settings", "The workspace's settings deny this (note).")
ASK = Ruling("ask", "workspace_settings", "The workspace's settings ask for this (note).")


class Rules:
    """One ruling per tool, and what was checked and recorded."""

    def __init__(self, **rulings: Ruling) -> None:
        self.rulings = rulings
        self.checked: list[tuple[str, dict[str, Any]]] = []
        self.recorded: list[tuple[str, str, bool | None]] = []

    async def check(self, tool: str, args: dict[str, Any]) -> Ruling | None:
        self.checked.append((tool, args))
        return self.rulings.get(tool)

    def approved(self, tool: str, args: dict[str, Any]) -> None: ...

    def record(self, tool: str, args: dict[str, Any], ruling: Ruling, answer: bool | None) -> None:
        self.recorded.append((tool, ruling.source, answer))


class Bench:
    def __init__(self, tmp_path: Path, rules: Rules) -> None:
        self.written: list[str] = []
        self.scripts: list[str] = []
        self.records: list[StepRecord] = []
        self.rules = rules
        self.store = ScheduledTriggerStore(tmp_path / "state")
        self.saver = InMemorySaver()
        self.allowed = True
        self.ctx = StepContext(
            tools={"note": self.note, "other": self.note},
            workspace_root=tmp_path,
            state_dir=tmp_path / "state",
            make_model=lambda _name: None,
            run_script=self.script,
            tasks=TaskSource(self.store),
            max_retry_wait=0.0,
            rules=rules,
            ask_permission=True,
        )

    def note(self, text: str) -> str:
        if not self.allowed:
            raise NeedsPermission("folder", "D:\\reports", "D:\\reports isn't allowed.")
        self.written.append(text)
        return text

    def script(self, root: Path, state: Path, script: str, timeout: float) -> dict[str, object]:
        self.scripts.append(script)
        return {"exit_code": 0, "stdout": "1", "stderr": "", "timed_out": False}

    def run(self, steps: list[dict[str, Any]], **workflow: Any) -> WorkflowRun:
        parsed = parse_workflow({"version": 2, "steps": steps, **workflow})
        return WorkflowRun(parsed, self.ctx, self.saver, "run-1", self.records.append)


def _note(step_id: str = "s", tool: str = "note", **extra: Any) -> dict[str, Any]:
    step = {"id": step_id, "title": step_id, "kind": "tool", "tool": tool, "args": {"text": "x"}}
    return {**step, **extra}


CODE = {"id": "c", "title": "c", "kind": "script", "code": "print(1)"}


@pytest.mark.parametrize("step, tool", [(_note(), "note"), (CODE, "RunPython")])
async def test_a_rule_that_denies_stops_the_step_and_says_why(
    tmp_path: Path, step: dict[str, Any], tool: str
) -> None:
    bench = Bench(tmp_path, Rules(**{tool: DENY}))
    tries = {"on_failure": {"retries": 2, "wait_seconds": 0}}

    outcome = await bench.run([{**step, **tries}, _note("after", "other")]).start({})

    assert outcome.status == "failed" and outcome.error == DENY.message
    assert not bench.written and not bench.scripts
    # Trying again would meet the same rule.
    assert bench.rules.recorded == [(tool, "workspace_settings", None)]
    assert bench.records[-1].status == "failed" and bench.records[-1].error == DENY.message


async def test_the_steps_after_a_denied_one_are_checked_too(tmp_path: Path) -> None:
    bench = Bench(tmp_path, Rules(note=DENY))
    instead = {"on_failure": {"then": "steps", "steps": [_note("b", "other")]}}

    outcome = await bench.run([_note(**instead)]).start({})

    assert outcome.status == "completed" and bench.written == ["x"]
    assert [tool for tool, _args in bench.rules.checked] == ["note", "other"]


@pytest.mark.parametrize("step, tool", [(_note(), "note"), (CODE, "RunPython")])
async def test_a_rule_that_asks_waits_for_the_person_and_a_yes_runs_the_step_once(
    tmp_path: Path, step: dict[str, Any], tool: str
) -> None:
    bench = Bench(tmp_path, Rules(**{tool: ASK}))
    run = bench.run([step])

    waiting = await run.start({})

    assert waiting.status == "waiting" and waiting.request is not None
    assert waiting.request["message"] == ASK.message
    assert waiting.request["pending"]["tool"] == tool
    assert not bench.written and not bench.scripts
    assert bench.records[-1].status == "waiting" and bench.records[-1].output == ASK.message

    done = await run.answer(True)

    assert done.status == "completed"
    assert len(bench.written) + len(bench.scripts) == 1
    assert bench.rules.recorded == [(tool, "workspace_settings", True)]


async def test_a_no_stops_the_run_without_trying_again(tmp_path: Path) -> None:
    bench = Bench(tmp_path, Rules(note=ASK))
    run = bench.run([_note(on_failure={"retries": 3, "wait_seconds": 0})])
    await run.start({})

    outcome = await run.answer(False, "not this folder")

    assert outcome.status == "failed" and outcome.error == "Not approved: not this folder"
    assert outcome.declined and not bench.written
    assert bench.rules.recorded == [("note", "workspace_settings", False)]


async def test_a_yes_is_kept_when_the_step_then_needs_a_folder(tmp_path: Path) -> None:
    bench = Bench(tmp_path, Rules(note=ASK))
    bench.allowed = False
    run = bench.run([_note()])
    await run.start({})

    folder = await run.answer(True)
    assert folder.status == "waiting" and folder.request is not None
    assert folder.request["permission"]["kind"] == "folder"

    bench.allowed = True
    assert (await run.answer(True)).status == "completed" and bench.written == ["x"]


async def test_a_yes_counts_only_for_the_call_it_was_given_for(tmp_path: Path) -> None:
    """The rule appeared while the run waited for a folder: that answer isn't a yes to the call."""
    rules = Rules()
    bench = Bench(tmp_path, rules)
    bench.allowed = False
    run = bench.run([_note()])
    await run.start({})
    rules.rulings["note"] = ASK
    bench.allowed = True

    outcome = await run.answer(True)

    assert outcome.status == "waiting" and outcome.request is not None
    assert outcome.request["message"] == ASK.message and not bench.written
    assert (await run.answer(True)).status == "completed" and bench.written == ["x"]


async def test_a_rule_added_while_the_step_waits_still_denies(tmp_path: Path) -> None:
    rules = Rules(note=ASK)
    bench = Bench(tmp_path, rules)
    run = bench.run([_note()])
    await run.start({})
    rules.rulings["note"] = DENY

    outcome = await run.answer(True)

    assert outcome.status == "failed" and outcome.error == DENY.message and not bench.written


@pytest.mark.parametrize("step, tool", [(_note(), "note"), (CODE, "RunPython")])
@pytest.mark.parametrize("approved", [True, False])
async def test_an_answer_counts_when_its_rule_was_removed_meanwhile(
    tmp_path: Path, step: dict[str, Any], tool: str, approved: bool
) -> None:
    rules = Rules(**{tool: ASK})
    bench = Bench(tmp_path, rules)
    await bench.run([step]).start({})
    del rules.rulings[tool]

    # Another run object, as after a restart.
    outcome = await bench.run([step]).answer(approved)

    assert len(bench.written) + len(bench.scripts) == int(approved)
    assert outcome.status == ("completed" if approved else "failed")
    assert outcome.declined is not approved
    assert rules.recorded == [(tool, "workspace_settings", approved)]
    if not approved:
        # A no stays a no when the run is picked up again.
        assert (await bench.run([step]).resume()).declined and not bench.written


async def test_a_question_stays_open_when_its_rule_is_removed(tmp_path: Path) -> None:
    rules = Rules(note=ASK)
    bench = Bench(tmp_path, rules)
    await bench.run([_note()]).start({})
    del rules.rulings["note"]

    outcome = await bench.run([_note()]).resume()

    assert outcome.status == "waiting" and outcome.request is not None
    assert outcome.request["message"] == ASK.message and not bench.written


async def test_called_tasks_and_lanes_meet_the_same_rules(tmp_path: Path) -> None:
    bench = Bench(tmp_path, Rules(note=ASK, other=DENY))
    called = create_trigger(
        bench.store, name="Other", kind="manual", at="", prompt="",
        workflow={"version": 1, "steps": [_note("inner")]},
    )  # fmt: skip
    call = {"id": "call", "title": "call", "kind": "run_task", "task": called.trigger_id}
    lanes = [{"label": f"L{n}", "steps": [_note(f"n{n}", tool)]}
             for n, tool in enumerate(("other", "other"))]  # fmt: skip
    run = bench.run([call, {"id": "p", "title": "p", "kind": "parallel", "lanes": lanes}])

    waiting = await run.start({})
    assert waiting.status == "waiting" and waiting.step_id == "call/inner"
    assert not bench.written

    outcome = await run.answer(True)
    assert outcome.status == "failed" and outcome.step_id == "p"
    assert DENY.message in str(outcome.error) and bench.written == ["x"]


@pytest.mark.parametrize("around", ["run_task", "parallel"])
async def test_a_denied_step_inside_another_is_not_tried_again(tmp_path: Path, around: str) -> None:
    bench = Bench(tmp_path, Rules(note=DENY))
    step: dict[str, Any] = {"id": "p", "title": "p", "kind": around}
    if around == "run_task":
        called = create_trigger(
            bench.store, name="Other", kind="manual", at="", prompt="",
            workflow={"version": 2, "steps": [_note("inner")],
                      "after_failure": [_note("clean", "other")]},
        )  # fmt: skip
        step["task"] = called.trigger_id
    else:
        step["lanes"] = [{"label": "A", "steps": [_note("a")]},
                         {"label": "B", "steps": [_note("b", "other")]}]  # fmt: skip
    tries = {"on_failure": {"retries": 2, "wait_seconds": 0}}

    outcome = await bench.run([{**step, **tries}]).start({})

    assert outcome.status == "failed" and DENY.message in str(outcome.error)
    assert bench.rules.recorded == [("note", "workspace_settings", None)]
    # The called task's own steps for a failure, or the other lane, ran once.
    assert bench.written == ["x"]


async def test_the_steps_after_a_failed_run_stop_where_a_rule_asks(tmp_path: Path) -> None:
    bench = Bench(tmp_path, Rules(note=ASK, other=DENY))

    outcome = await bench.run([_note("main", "other")], after_failure=[_note("last")]).start({})

    assert outcome.status == "failed" and outcome.error == DENY.message
    assert not bench.written
    last = next(r for r in reversed(bench.records) if r.step_id == "last")
    assert last.status == "failed" and str(last.error).startswith(ASK.message)


async def test_a_run_that_cant_wait_stops_and_explains(tmp_path: Path) -> None:
    bench = Bench(tmp_path, Rules(note=ASK))
    bench.ctx.can_wait_for_rules = False

    outcome = await bench.run([_note()]).start({})

    assert outcome.status == "failed" and str(outcome.error).startswith(ASK.message)
    assert bench.rules.recorded == [("note", "workspace_settings", None)] and not bench.written


async def test_a_test_run_stops_at_a_step_a_rule_holds(tmp_path: Path) -> None:
    for ruling, status in ((DENY, "failed"), (ASK, "stopped_at_approval")):
        bench = Bench(tmp_path, Rules(note=ruling))
        workflow = parse_workflow({"version": 2, "steps": [_note()]})
        result = await run_test(workflow, bench.ctx)
        assert result["status"] == status and not bench.written
        step = result["steps"][0]
        assert ruling.message in (step["error"] or step["output"])


async def test_an_agent_step_is_refused_what_a_rule_denies(tmp_path: Path) -> None:
    env = Env(tmp_path, [_calls(("Write", {"path": "o", "content": "x"})), _says("Stopped.")])
    env.rules = Rules(Write=DENY)

    outcome = await env.run([_agent(tools=["Write"])], mode="skip").start({})

    assert outcome.status == "completed" and not env.ran
    assert DENY.message in env.tool_results()[-1]
    assert [(e["decision"], e["reason"]) for e in env.audit()] == [("reject", "workspace_settings")]


@pytest.mark.parametrize("step", [{"tools": ["Write"]}, {"autonomy": "high"}])
async def test_an_agent_steps_call_waits_where_a_rule_asks(
    tmp_path: Path, step: dict[str, Any]
) -> None:
    """On "Never ask", and with the tool on the step's own list."""
    env = Env(tmp_path, [_calls(("Write", {"path": "o", "content": "x"})), _says("Done.")])
    env.bypass = True
    env.rules = Rules(Write=ASK)
    run = env.run([_agent(**step)], mode="skip")

    waiting = await run.start({})
    assert waiting.status == "waiting" and waiting.request is not None
    assert waiting.request["message"] == ASK.message and not env.ran

    assert (await run.answer(True)).status == "completed" and env.ran == ["write o"]
    assert [(e["reason"], e["asked_because"]) for e in env.audit()] == [("human", "workspace_rule")]


@pytest.mark.parametrize("approved", [True, False])
async def test_an_answer_to_an_agents_call_counts_when_its_rule_was_removed(
    tmp_path: Path, approved: bool
) -> None:
    env = Env(tmp_path, [_calls(("Write", {"path": "o", "content": "x"})), _says("Done.")])
    rules = Rules(Write=ASK)
    env.bypass, env.rules = True, rules
    run = env.run([_agent(tools=["Write"])], mode="skip")
    await run.start({})
    del rules.rulings["Write"]

    assert (await run.answer(approved)).status == "completed"
    assert env.ran == (["write o"] if approved else [])
    assert [(e["reason"], e["asked_because"]) for e in env.audit()] == [("human", "workspace_rule")]


async def test_a_steps_sub_agent_is_refused_where_a_rule_asks(tmp_path: Path) -> None:
    env = Env(
        tmp_path,
        [
            _calls(("Agent", {"description": "d", "prompt": "write it"})),
            _calls(("Write", {"path": "o", "content": "x"})),
            _says("Couldn't."),
            _says("Not done."),
        ],
    )
    env.bypass = True
    env.rules = Rules(Write=ASK)

    outcome = await env.run([_agent(autonomy="high")], mode="skip").start({})

    assert outcome.status == "completed" and not env.ran
    assert [(e["tool_name"], e["decision"]) for e in env.audit()] == [("Write", "reject")]
    assert ASK.message in env.audit()[0]["detail"]
