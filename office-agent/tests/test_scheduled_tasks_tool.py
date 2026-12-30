from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from coscribe.runtime import get_tool_metadata
from coscribe.tools.bookkeeping.scheduled_tasks import (
    MAX_NOTES_CHARS,
    MAX_RUNS_KEPT,
    ScheduledTrigger,
    ScheduledTriggerStore,
    ScheduleRule,
    build_scheduled_task_tools,
    compute_next_run_at,
    create_trigger,
    edit_draft,
    parse_run_thread_id,
    patch_trigger,
    run_thread_id,
    update_trigger,
)


def _tools_by_name(state_dir: Path, thread_id: str | None = None) -> dict[str, object]:
    return {
        tool.__name__: tool  # type: ignore[attr-defined]
        for tool in build_scheduled_task_tools(state_dir, thread_id)
    }


# -- compute_next_run_at --


def test_compute_next_run_at_once_future() -> None:
    now = datetime(2026, 1, 1, 10, 0, 0)
    rule = ScheduleRule(kind="once", at="2026-01-02T09:00:00")
    assert compute_next_run_at(rule, now) == "2026-01-02T09:00:00"


def test_compute_next_run_at_once_past_returns_none() -> None:
    now = datetime(2026, 1, 2, 10, 0, 0)
    rule = ScheduleRule(kind="once", at="2026-01-01T09:00:00")
    assert compute_next_run_at(rule, now) is None


def test_compute_next_run_at_daily_rolls_to_tomorrow_if_time_passed() -> None:
    now = datetime(2026, 1, 1, 10, 0, 0)
    rule = ScheduleRule(kind="daily", at="09:00")
    assert compute_next_run_at(rule, now) == "2026-01-02T09:00:00"


def test_compute_next_run_at_daily_stays_today_if_time_not_passed() -> None:
    now = datetime(2026, 1, 1, 10, 0, 0)
    rule = ScheduleRule(kind="daily", at="11:00")
    assert compute_next_run_at(rule, now) == "2026-01-01T11:00:00"


def test_compute_next_run_at_weekly_upcoming_this_week() -> None:
    now = datetime(2026, 1, 28, 10, 0, 0)  # Wednesday
    assert now.weekday() == 2
    rule = ScheduleRule(kind="weekly", at="09:00", weekday=5)  # Saturday
    assert compute_next_run_at(rule, now) == "2026-01-31T09:00:00"


def test_compute_next_run_at_weekly_rolls_to_next_week_if_passed() -> None:
    now = datetime(2026, 1, 31, 10, 0, 0)  # Saturday, target time already passed
    assert now.weekday() == 5
    rule = ScheduleRule(kind="weekly", at="09:00", weekday=5)
    assert compute_next_run_at(rule, now) == "2026-02-07T09:00:00"


def test_compute_next_run_at_weekly_requires_weekday() -> None:
    with pytest.raises(ValueError, match="weekday"):
        compute_next_run_at(ScheduleRule(kind="weekly", at="09:00"), datetime.now())


def test_compute_next_run_at_monthly_later_this_month() -> None:
    now = datetime(2026, 1, 28, 10, 0, 0)
    rule = ScheduleRule(kind="monthly", at="09:00", day_of_month=30)
    assert compute_next_run_at(rule, now) == "2026-01-30T09:00:00"


def test_compute_next_run_at_monthly_clamps_to_month_end() -> None:
    # Jan 31st already passed -> Feb has no 31st, clamp to 28 (2026 not leap)
    now = datetime(2026, 1, 31, 10, 0, 0)
    rule = ScheduleRule(kind="monthly", at="09:00", day_of_month=31)
    assert compute_next_run_at(rule, now) == "2026-02-28T09:00:00"


def test_compute_next_run_at_monthly_requires_day_of_month() -> None:
    with pytest.raises(ValueError, match="day_of_month"):
        compute_next_run_at(ScheduleRule(kind="monthly", at="09:00"), datetime.now())


def test_compute_next_run_at_unknown_kind_raises() -> None:
    with pytest.raises(ValueError, match="Unknown schedule kind"):
        compute_next_run_at(ScheduleRule(kind="yearly", at="09:00"), datetime.now())


def test_compute_next_run_at_manual_is_always_none() -> None:
    # "at" is unused/meaningless for "manual" -- confirms it's never even
    # parsed (an invalid "at" would raise inside _parse_hhmm if it were).
    rule = ScheduleRule(kind="manual", at="not a real time")
    assert compute_next_run_at(rule, datetime.now()) is None


def test_compute_next_run_at_hourly_uses_only_the_minute() -> None:
    now = datetime(2026, 1, 1, 10, 20, 0)
    # "at"'s hour (14) is irrelevant -- only :45 matters, and 10:45 is
    # still ahead of 10:20 today.
    rule = ScheduleRule(kind="hourly", at="14:45")
    assert compute_next_run_at(rule, now) == "2026-01-01T10:45:00"


def test_compute_next_run_at_hourly_rolls_to_the_next_hour_if_minute_passed() -> None:
    now = datetime(2026, 1, 1, 10, 50, 0)
    rule = ScheduleRule(kind="hourly", at="00:20")
    assert compute_next_run_at(rule, now) == "2026-01-01T11:20:00"


def test_compute_next_run_at_weekdays_skips_saturday_and_sunday() -> None:
    now = datetime(2026, 1, 30, 10, 0, 0)  # Friday, target time already passed
    assert now.weekday() == 4
    rule = ScheduleRule(kind="weekdays", at="09:00")
    # Saturday 31st and Sunday Feb 1st both skipped -> Monday Feb 2nd.
    assert compute_next_run_at(rule, now) == "2026-02-02T09:00:00"


def test_compute_next_run_at_weekdays_stays_within_the_same_week() -> None:
    now = datetime(2026, 1, 28, 10, 0, 0)  # Wednesday, target time not yet passed
    assert now.weekday() == 2
    rule = ScheduleRule(kind="weekdays", at="11:00")
    assert compute_next_run_at(rule, now) == "2026-01-28T11:00:00"


def test_compute_next_run_at_start_date_floors_the_first_occurrence() -> None:
    now = datetime(2026, 1, 1, 10, 0, 0)
    rule = ScheduleRule(kind="daily", at="09:00", start_date="2026-01-10")
    # Without start_date this would be tomorrow (Jan 2); start_date pushes
    # the very first occurrence out to Jan 10 instead.
    assert compute_next_run_at(rule, now) == "2026-01-10T09:00:00"


def test_compute_next_run_at_start_date_in_the_past_is_a_no_op() -> None:
    now = datetime(2026, 1, 15, 10, 0, 0)
    rule = ScheduleRule(kind="daily", at="09:00", start_date="2026-01-01")
    assert compute_next_run_at(rule, now) == "2026-01-16T09:00:00"


# -- create_trigger / CreateScheduledTask validation --


def test_create_trigger_rejects_unknown_kind(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    with pytest.raises(ValueError, match="kind must be one of"):
        create_trigger(store, name="x", kind="yearly", at="09:00", prompt="p")


def test_create_trigger_manual_kind_has_no_next_run_at_and_does_not_raise(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    trigger = create_trigger(store, name="x", kind="manual", at="", prompt="p")
    assert trigger.next_run_at is None
    assert trigger.enabled is True  # created enabled, just never auto-fires


def test_create_trigger_rejects_unknown_approval_mode(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    with pytest.raises(ValueError, match="approval_mode must be one of"):
        create_trigger(
            store,
            name="x",
            kind="daily",
            at="09:00",
            prompt="p",
            approval_mode="yolo",
        )


def test_create_trigger_persists_model_and_approval_mode(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    trigger = create_trigger(
        store,
        name="x",
        kind="daily",
        at="09:00",
        prompt="p",
        model="anthropic:claude-opus-5",
        approval_mode="skip",
    )
    assert trigger.model == "anthropic:claude-opus-5"
    assert trigger.approval_mode == "skip"

    reloaded = store.load(trigger.trigger_id)
    assert reloaded is not None
    assert reloaded.model == "anthropic:claude-opus-5"
    assert reloaded.approval_mode == "skip"


def test_scheduled_trigger_from_dict_defaults_approval_mode_for_old_records(tmp_path: Path) -> None:
    """A trigger persisted before approval_mode existed has no such key on
    disk -- from_dict must default it to "manual", the real pre-existing
    behavior (ChatSessionLG.accept_edits itself defaults to False), not
    silently change what an old trigger does."""
    trigger = ScheduledTrigger.from_dict(
        {
            "trigger_id": "old-1",
            "name": "Pre-existing task",
            "thread_id": "scheduled-old-1",
            "schedule": {"kind": "daily", "at": "09:00", "weekday": None, "day_of_month": None},
            "enabled": True,
            "created_at": datetime.now().isoformat(),
            "next_run_at": None,
            "prompt": "p",
        }
    )
    assert trigger.approval_mode == "manual"
    assert trigger.model is None
    assert trigger.schedule.start_date is None


# -- update_trigger --


def test_update_trigger_changes_name_schedule_and_permission_fields(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    created = create_trigger(store, name="Old name", kind="daily", at="09:00", prompt="old prompt")

    updated = update_trigger(
        store,
        created.trigger_id,
        name="New name",
        kind="weekly",
        at="10:00",
        weekday=2,
        prompt="new prompt",
        model="anthropic:claude-opus-5",
        approval_mode="auto",
    )

    assert updated.trigger_id == created.trigger_id  # identity preserved
    assert updated.created_at == created.created_at
    assert updated.name == "New name"
    assert updated.schedule.kind == "weekly"
    assert updated.schedule.weekday == 2
    assert updated.prompt == "new prompt"
    assert updated.model == "anthropic:claude-opus-5"
    assert updated.approval_mode == "auto"

    reloaded = store.load(created.trigger_id)
    assert reloaded is not None
    assert reloaded.name == "New name"


def test_patch_keeps_what_another_save_changed_meanwhile(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    step = {"id": "a", "kind": "tool", "title": "A", "tool": "Read", "args": {"path": "x"}}
    created = create_trigger(
        store, name="Export", kind="daily", at="09:00", prompt="", workflow={"steps": [step]}
    )
    revised = {"steps": [step, {**step, "id": "b", "title": "B"}]}
    patch_trigger(store, created.trigger_id, {"workflow": revised})
    # A settings form that loaded the task before the revision was saved.
    patch_trigger(store, created.trigger_id, {"approval_mode": "auto", "name": "Monthly export"})

    reloaded = store.load(created.trigger_id)
    assert reloaded is not None
    assert [s["id"] for s in reloaded.workflow["steps"]] == ["a", "b"]
    assert (reloaded.name, reloaded.approval_mode) == ("Monthly export", "auto")
    with pytest.raises(ValueError, match="Can't change runs"):
        patch_trigger(store, created.trigger_id, {"runs": []})


def test_saving_a_draft_into_a_task_is_remembered_once(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    step = {"id": "a", "kind": "tool", "title": "A", "tool": "Read", "args": {"path": "x"}}
    created = create_trigger(
        store, name="Export", kind="daily", at="09:00", prompt="", workflow={"steps": [step]}
    )

    patch_trigger(store, created.trigger_id, {"workflow": {"steps": [step]}, "from_draft": "d1"})
    patch_trigger(store, created.trigger_id, {"name": "Export 2", "from_draft": "d1"})
    patch_trigger(store, created.trigger_id, {"from_draft": "d2"})

    reloaded = store.load(created.trigger_id)
    assert reloaded is not None and reloaded.drafts == ["d1", "d2"]
    assert reloaded.to_dict()["drafts"] == ["d1", "d2"]


def test_update_trigger_preserves_enabled_state(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    created = create_trigger(store, name="x", kind="daily", at="09:00", prompt="p")
    created.enabled = False
    store.save(created)

    updated = update_trigger(
        store, created.trigger_id, name="x", kind="daily", at="10:00", prompt="p"
    )

    assert updated.enabled is False


def test_update_trigger_unknown_id_raises_keyerror(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    with pytest.raises(KeyError):
        update_trigger(store, "does-not-exist", name="x", kind="daily", at="09:00", prompt="p")


def test_update_trigger_same_validation_as_create(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    created = create_trigger(store, name="x", kind="daily", at="09:00", prompt="p")
    with pytest.raises(ValueError, match="prompt cannot be blank"):
        update_trigger(store, created.trigger_id, name="x", kind="daily", at="09:00", prompt="  ")


# -- model-callable tools --


def test_create_scheduled_task_tool_persists_and_lists(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    created = tools["CreateScheduledTask"](
        name="Daily standup notes", kind="daily", at="09:00", prompt="Summarize yesterday"
    )
    assert created["name"] == "Daily standup notes"
    assert created["enabled"] is True

    listed = tools["ListScheduledTasks"]()
    assert [t["trigger_id"] for t in listed] == [created["trigger_id"]]


def test_pause_then_resume_recomputes_next_run_at(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    created = tools["CreateScheduledTask"](name="x", kind="daily", at="09:00", prompt="p")

    paused = tools["PauseScheduledTask"](trigger_id=created["trigger_id"])
    assert paused["enabled"] is False

    # Directly mutate the stored next_run_at to a stale past value (as if
    # this task had been paused for a very long time), then resume --
    # resuming must recompute forward from *now*, not just flip enabled
    # back and leave the stale value in place (which would make it fire
    # immediately, potentially many times, on the very next poll).
    stale_value = (datetime.now() - timedelta(days=100)).isoformat()
    store = ScheduledTriggerStore(tmp_path)
    stale = store.load(created["trigger_id"])
    assert stale is not None
    stale.next_run_at = stale_value
    store.save(stale)

    resumed = tools["ResumeScheduledTask"](trigger_id=created["trigger_id"])
    assert resumed["enabled"] is True
    assert resumed["next_run_at"] > datetime.now().isoformat()
    assert resumed["next_run_at"] != stale_value


def test_pause_unknown_trigger_raises(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    with pytest.raises(KeyError):
        tools["PauseScheduledTask"](trigger_id="does-not-exist")


def test_delete_scheduled_task(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    created = tools["CreateScheduledTask"](name="x", kind="daily", at="09:00", prompt="p")

    store = ScheduledTriggerStore(tmp_path)
    _, run, _ = store.start_run(created["trigger_id"], "manual")
    with pytest.raises(ValueError, match="Stop the running task"):
        tools["DeleteScheduledTask"](trigger_id=created["trigger_id"])
    store.finish_run(created["trigger_id"], run.run_id, "completed")
    tools["DeleteScheduledTask"](trigger_id=created["trigger_id"])

    assert tools["ListScheduledTasks"]() == []
    with pytest.raises(KeyError):
        tools["DeleteScheduledTask"](trigger_id=created["trigger_id"])


def test_listing_is_global_not_scoped_to_a_single_thread(tmp_path: Path) -> None:
    # Two separate toolkits built against the same state_dir must see
    # each other's tasks -- tasks aren't scoped to the creating thread.
    tools_a = _tools_by_name(tmp_path)
    tools_b = _tools_by_name(tmp_path)
    tools_a["CreateScheduledTask"](name="from a", kind="daily", at="09:00", prompt="p")

    listed_from_b = tools_b["ListScheduledTasks"]()

    assert [t["name"] for t in listed_from_b] == ["from a"]


# -- risk classification --


def test_mutating_tools_are_write_local_and_gated(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    for name in (
        "CreateScheduledTask",
        "PauseScheduledTask",
        "ResumeScheduledTask",
        "DeleteScheduledTask",
    ):
        metadata = get_tool_metadata(tools[name])
        assert metadata.risk_category == "WRITE_LOCAL"
        assert metadata.requires_approval is True


def test_list_scheduled_tasks_is_read_and_ungated(tmp_path: Path) -> None:
    tools = _tools_by_name(tmp_path)
    metadata = get_tool_metadata(tools["ListScheduledTasks"])
    assert metadata.risk_category == "READ"
    assert metadata.requires_approval is False


# -- runs --


def test_run_thread_ids_round_trip_and_reject_other_threads() -> None:
    assert parse_run_thread_id(run_thread_id("abc123", "r1")) == ("abc123", "r1")
    assert parse_run_thread_id(run_thread_id("has-dash", "r1")) == ("has-dash", "r1")
    assert parse_run_thread_id("scheduled-abc123") is None  # pre-per-run shared thread
    assert parse_run_thread_id("t_ordinary") is None


def test_start_and_finish_run_record_each_run_separately(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    created = create_trigger(store, name="x", kind="manual", at="", prompt="p")

    _, first, _ = store.start_run(created.trigger_id, "manual")
    store.finish_run(created.trigger_id, first.run_id, "completed")
    _, second, _ = store.start_run(created.trigger_id, "scheduled")

    resolved = store.load(created.trigger_id)
    assert resolved is not None
    assert [(r.run_id, r.status, r.source) for r in resolved.runs] == [
        (first.run_id, "completed", "manual"),
        (second.run_id, "running", "scheduled"),
    ]
    assert first.thread_id != second.thread_id
    assert resolved.last_run_status == "running"


def test_finish_run_keeps_edits_made_while_the_run_was_in_progress(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    created = create_trigger(store, name="Old", kind="manual", at="", prompt="p")
    _, run, _ = store.start_run(created.trigger_id, "manual")

    update_trigger(store, created.trigger_id, name="Renamed", kind="manual", at="", prompt="p2")
    store.finish_run(created.trigger_id, run.run_id, "completed")

    resolved = store.load(created.trigger_id)
    assert resolved is not None
    assert resolved.name == "Renamed"
    assert resolved.prompt == "p2"
    assert resolved.runs[0].status == "completed"


def test_start_run_prunes_the_oldest_runs_beyond_the_limit(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    created = create_trigger(store, name="x", kind="manual", at="", prompt="p")
    active = store.start_run(created.trigger_id, "manual")[1]
    first_run_id = store.start_run(created.trigger_id, "manual")[1].run_id
    store.finish_run(created.trigger_id, first_run_id, "completed")
    for _ in range(MAX_RUNS_KEPT - 2):
        store.start_run(created.trigger_id, "manual")

    _, _, pruned = store.start_run(created.trigger_id, "manual")

    assert [r.run_id for r in pruned] == [first_run_id]
    resolved = store.load(created.trigger_id)
    assert resolved is not None
    assert len(resolved.runs) == MAX_RUNS_KEPT
    assert resolved.find_run(active.run_id) == active
    _, _, pruned = store.start_run(created.trigger_id, "manual")
    assert pruned == []


def test_a_pre_per_run_trigger_surfaces_its_shared_thread_as_one_run() -> None:
    trigger = ScheduledTrigger.from_dict(
        {
            "trigger_id": "old-2",
            "name": "Old task",
            "thread_id": "scheduled-old-2",
            "schedule": {"kind": "manual", "at": ""},
            "enabled": True,
            "created_at": datetime.now().isoformat(),
            "next_run_at": None,
            "prompt": "p",
            "last_run_at": "2026-09-01T09:00:00",
            "last_run_status": "completed",
        }
    )
    [run] = trigger.runs
    assert run.thread_id == "scheduled-old-2"
    assert run.status == "completed"
    assert trigger.notes_enabled is True


# -- notes --


def test_notes_round_trip_and_are_deleted_with_the_task(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    created = create_trigger(store, name="x", kind="manual", at="", prompt="p")
    assert store.read_notes(created.trigger_id) == ""

    store.write_notes(created.trigger_id, "left off at row 40")
    assert store.read_notes(created.trigger_id) == "left off at row 40"

    store.delete(created.trigger_id)
    assert store.read_notes(created.trigger_id) == ""


def test_notes_over_the_size_limit_are_rejected(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    created = create_trigger(store, name="x", kind="manual", at="", prompt="p")
    with pytest.raises(ValueError, match="condense"):
        store.write_notes(created.trigger_id, "x" * (MAX_NOTES_CHARS + 1))


def test_update_task_notes_tool_exists_only_in_a_run_thread_and_targets_its_task(
    tmp_path: Path,
) -> None:
    store = ScheduledTriggerStore(tmp_path)
    created = create_trigger(store, name="x", kind="manual", at="", prompt="p")
    assert "UpdateTaskNotes" not in _tools_by_name(tmp_path)
    assert "UpdateTaskNotes" not in _tools_by_name(tmp_path, "t_ordinary")

    tools = _tools_by_name(tmp_path, run_thread_id(created.trigger_id, "r1"))
    tools["UpdateTaskNotes"](notes="  remember the new login URL  ")  # type: ignore[operator]

    assert store.read_notes(created.trigger_id) == "remember the new login URL"
    assert get_tool_metadata(tools["UpdateTaskNotes"]).requires_approval is False  # type: ignore[arg-type]


def test_scheduled_task_poll_cannot_overlap_trigger_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from concurrent.futures import ThreadPoolExecutor

    writer = ScheduledTriggerStore(tmp_path)
    reader = ScheduledTriggerStore(tmp_path)
    task = create_trigger(writer, name="poll", kind="manual", at="", prompt="read")
    original = Path.read_text
    seen = []

    def can_replace() -> bool:
        if not writer._run_lock.acquire(blocking=False):
            return False
        writer._run_lock.release()
        return True

    def read(path, *args, **kwargs):
        if path.parent == writer.root:
            seen.append(path.name)
            # Windows cannot replace the JSON while a reader has it open.
            assert not pool.submit(can_replace).result()
        return original(path, *args, **kwargs)

    with ThreadPoolExecutor(max_workers=1) as pool:
        monkeypatch.setattr(Path, "read_text", read)
        assert reader.load(task.trigger_id) == task
        assert reader.list_all() == [task]
    assert seen == [f"{task.trigger_id}.json"] * 2


def _next_year() -> str:
    return f"{datetime.now().year + 1}"


_LATER = _next_year() + "-03-01"


@pytest.mark.parametrize(
    "schedule",
    [
        {"kind": "once", "at": _next_year() + "-04-25T10:15"},
        {"kind": "hourly", "at": "00:45", "start_date": _LATER},
        {"kind": "daily", "at": "16:30", "start_date": _LATER},
        {"kind": "weekdays", "at": "07:05", "start_date": _LATER},
        {"kind": "weekly", "at": "09:00", "weekday": 4, "start_date": _LATER},
        {"kind": "monthly", "at": "09:00", "day_of_month": 31, "start_date": _LATER},
    ],
    ids=lambda schedule: schedule["kind"],
)
def test_a_draft_that_changes_something_else_keeps_the_whole_schedule(
    tmp_path: Path, schedule: dict[str, Any]
) -> None:
    store = ScheduledTriggerStore(tmp_path)
    task = create_trigger(store, name="Send", prompt="Send it", **schedule)

    draft = edit_draft(store, {"trigger_id": task.trigger_id, "name": "Send the report"})

    assert {key: draft.get(key) for key in schedule} == schedule


def test_a_one_time_task_that_already_ran_can_still_be_renamed(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    later = _next_year() + "-04-25T10:15"
    task = create_trigger(store, name="Send", kind="once", at=later, prompt="p")
    past = replace(task.schedule, at="2020-04-25T10:15")
    store.save(replace(task, schedule=past, next_run_at=None))

    renamed = patch_trigger(store, task.trigger_id, {"name": "Sent"})

    assert (renamed.name, renamed.schedule, renamed.next_run_at) == ("Sent", past, None)
    with pytest.raises(ValueError, match="must be in the future"):
        patch_trigger(store, task.trigger_id, {"at": "2020-05-01T10:15"})


@pytest.mark.parametrize("invalid", [
    {"width": True, "height": 768}, {"width": "1440", "height": 900},
    {"width": 1280, "height": 720.5}, {"width": 1024}, {"height": 768},
    {"width": 319, "height": 768}, {"width": 1440, "height": 0},
    {"width": 3841, "height": 1080}, {"width": 1280, "height": 2161},
    {"width": 1440, "height": 900, "saved_workflow": True},
])
def test_invalid_browser_viewport_keeps_saved_task(tmp_path: Path, invalid: dict[str, Any]) -> None:
    store = ScheduledTriggerStore(tmp_path)
    task = create_trigger(store, name="Report", kind="manual", at="", prompt="Open report")
    with pytest.raises(ValueError):
        patch_trigger(store, task.trigger_id, {"name": "Changed", "browser_viewport": invalid})
    saved = store.load(task.trigger_id)
    assert saved is not None and saved.to_dict() == task.to_dict()


def test_browser_size_belongs_to_the_run_after_edit_and_reopen(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    viewport = {"width": 1440, "height": 900}
    next_size = {"width": 1440, "height": 640}
    task = create_trigger(
        store, name="Report", kind="manual", at="", prompt="", browser_viewport=viewport,
        workflow={"steps": [{"id": "open", "kind": "tool", "title": "Open", "tool": "OpenPage",
                             "args": {"url": "https://reports.example.com"}}]},
    )
    tid = task.trigger_id
    _, run, _ = store.start_run(tid, "manual")
    first = run.run_id
    store.finish_run(tid, first, "failed", "try again")
    updated = patch_trigger(store, tid, {"browser_viewport": next_size})
    assert updated.permissions == task.permissions and updated.workflow == task.workflow
    assert updated.environment == task.environment and updated.approval_mode == task.approval_mode
    restored = ScheduledTriggerStore(tmp_path)
    restored.reopen_run(tid, first)
    again = restored.load(tid)
    assert again and again.runs[-1].to_dict()["browser_viewport"] == viewport
    restored.finish_run(tid, first, "completed")
    _, second, _ = restored.start_run(tid, "manual")
    assert second.to_dict()["browser_viewport"] == next_size
    old = task.to_dict()
    del old["browser_viewport"]
    legacy = ScheduledTrigger.from_dict(old)
    assert legacy.browser_viewport is None
    assert "browser_viewport" not in legacy.to_dict()


def test_model_schedule_tools_propose_a_pair_without_changing_approval(tmp_path: Path) -> None:
    from langchain_core.tools import tool as wrap

    tools = _tools_by_name(tmp_path)
    create = wrap(tools["CreateScheduledTask"])
    edit = wrap(tools["EditScheduledTask"])
    args = {"name": "Export", "kind": "daily", "at": "09:00", "prompt": "Read today's sales"}
    with pytest.raises(ValueError):
        create.invoke({**args, "browser_viewport": {"height": 700}})
    proposed = {"width": 1600, "height": 900}
    task = create.invoke({**args, "browser_viewport": proposed})
    assert task["browser_viewport"] == proposed
    renamed = edit.invoke({"trigger_id": task["trigger_id"], "name": "Revised"})
    assert renamed["browser_viewport"] == proposed
    smaller = {"width": 1280, "height": 720}
    changed = edit.invoke({"trigger_id": task["trigger_id"], "browser_viewport": smaller})
    assert changed["browser_viewport"] == smaller
    assert changed["approval_mode"] == task["approval_mode"] == "manual"
