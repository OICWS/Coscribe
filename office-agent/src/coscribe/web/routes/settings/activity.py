"""Read-only Settings activity and the original local audit log."""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from ....runtime_lg import AuditLog, AuditReason
from ...state import AppState

_REASONS: dict[AuditReason, str] = {
    "human": "A person made this choice.",
    "hook_veto": "A hook blocked the action before it ran.",
    "plan_mode": "Plan mode only allows reading.",
    "capability_off": "This capability was turned off in Settings.",
    "auto_review_block": "The automatic reviewer blocked this action.",
    "auto_review": "The automatic reviewer approved this action.",
    "auto_mode_edit": "Auto mode allowed an edit in the conversation’s folders.",
    "static_refuse": "A safety rule blocked this command.",
    "static_allow": "A rule allowed this read-only command.",
    "exec_policy": "A command policy decided whether this could run.",
    "workspace_settings": "A permission rule for this workspace applied.",
    "code_allowed": "Code was allowed to run in this conversation.",
    "accept_edits": "Accept edits mode allowed this local change.",
    "approval_mode_auto": "The task allowed automatic approval.",
    "approval_mode_skip": "The task was set to skip approval.",
    "allowed_similar": "You previously allowed similar actions.",
    "bypass": "Bypass mode allowed this action without asking.",
    "preapproved": "This tool had approval in advance.",
    "stopped": "The run stopped before approval.",
    "unattended": "Nobody was available to answer the request.",
    "workflow_step": "The workflow step’s permissions determined this decision.",
    "trigger_check": "A task checked a connector for new items.",
    "webhook_event": "A task received a webhook event.",
}


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    log = AuditLog(state.settings.state_dir)

    def activity(
        limit: Annotated[int, Query(ge=1, le=100)] = 30,
        before: Annotated[int | None, Query(ge=0)] = None,
        thread_id: str | None = None,
    ) -> dict[str, Any]:
        entries, cursor = log.read_all(limit=limit, before=before, thread_id=thread_id)
        return {
            "entries": [
                {**asdict(e), "reason_text": _REASONS.get(e.reason, "No explanation recorded.")}
                for e in entries
            ],
            "next_before": cursor,
            "has_file": log.path.is_file(),
        }

    def activity_file() -> FileResponse:
        if not log.path.is_file():
            raise HTTPException(status_code=404, detail="No activity recorded yet.")
        return FileResponse(log.path, media_type="application/x-ndjson", filename=log.path.name)

    router.add_api_route("/api/settings/activity", activity, methods=["GET"])
    router.add_api_route(
        "/api/settings/activity/file", activity_file, methods=["GET"], response_class=FileResponse
    )
    return router
