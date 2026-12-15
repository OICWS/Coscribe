"""The scheduled run owner records the outcome, including a cancelled executor."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from ..tools import ScheduledRun, ScheduledTrigger, ScheduledTriggerStore


async def drive_scheduled(
    store: ScheduledTriggerStore,
    trigger: ScheduledTrigger,
    run: ScheduledRun,
    execute: Callable[[], Awaitable[tuple[str, str | None]]],
) -> ScheduledRun | None:
    try:
        status, error = await execute()
    except asyncio.CancelledError:
        store.finish_run(trigger.trigger_id, run.run_id, "stopped")
        raise
    except Exception as exc:
        logging.getLogger(__name__).exception(
            "scheduled run %s of trigger %s failed", run.run_id, trigger.trigger_id
        )
        status, error = "failed", str(exc)
    updated = store.finish_run(trigger.trigger_id, run.run_id, status, error)
    return updated.find_run(run.run_id) if updated is not None else None
