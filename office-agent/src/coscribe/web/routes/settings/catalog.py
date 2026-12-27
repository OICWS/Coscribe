"""Slash commands and the tool list."""

from __future__ import annotations

import inspect
from typing import Any

from fastapi import (
    APIRouter,
)

from ....coordinator import build_coordinator_agent
from ....runtime import get_tool_metadata
from ....tool_titles import tool_title
from ....tools import (
    is_read_only,
    load_builtin_skills,
    load_skills,
)
from ....workflows import describe_params, tool_description
from ...state import AppState

# The app's own controls cover /plan, /accept-edits, /auto, /stop and /saveworkflow: typed, they
# still run, but the menu leaves them out.
FIXED_COMMANDS = [
    {"name": "compact", "description": "Summarize this conversation to free up context"},
    {
        "name": "clear",
        "description": "Archive this conversation and start a new one in the same workspace",
    },
    {"name": "doctor", "description": "Check what coscribe needs on this computer"},
    {
        "name": "fork",
        "description": "Copy this conversation into a new one and open it (usage: /fork [name])",
    },
    {"name": "init", "description": "Explore the workspace and write or refresh OVERVIEW.md"},
    {
        "name": "create-skill",
        "description": "Turn this conversation into a reusable skill (usage: /create-skill <name>)",
    },
]


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    settings = state.settings
    _session_extra_tools = state.session_extra_tools

    @router.get("/api/commands")
    async def get_commands() -> list[dict[str, str]]:
        # Marked, so that the page says what they do in its own language; a skill's text is its
        # author's.
        commands = [{**command, "source": "app"} for command in FIXED_COMMANDS]
        for skill in load_builtin_skills() + load_skills(settings.skills_dir):
            # skill.slug, not skill.name -- "name" here means "the literal
            # token typed after /", same as every FIXED_COMMANDS entry
            # above (e.g. "accept-edits", not a display label); a skill's
            # own display name can contain spaces ("Skill Creator") and
            # was never usable as that token to begin with -- see
            # conversation/session.py's skills_by_slug for the matching half.
            commands.append({"name": skill.slug, "description": skill.description})
        return commands

    @router.get("/api/tools")
    async def get_tools() -> dict[str, Any]:
        agent = build_coordinator_agent(settings, thread_id="__tools_probe__")
        tools = []
        # Connected connectors' tools can be workflow steps too.
        for connector_tool in _session_extra_tools():
            metadata = get_tool_metadata(connector_tool)
            if not (metadata.category or "").startswith("mcp:"):
                continue
            tools.append(
                {
                    "name": connector_tool.name,
                    "title": tool_title(connector_tool.name),
                    "category": metadata.category,
                    "risk_category": metadata.risk_category,
                    "requires_approval": metadata.requires_approval,
                    "description": tool_description(connector_tool).split(". ")[0],
                    "params": describe_params(connector_tool),
                    # Only a read-only tool may be asked for new items unconfirmed (decision 0039).
                    "read_only": is_read_only(connector_tool),
                }
            )
        for tool in agent.tools:
            metadata = get_tool_metadata(tool)
            doc = inspect.getdoc(tool) or ""
            # The docstring's first sentence, which often wraps past its
            # first line.
            first_paragraph = " ".join(doc.split("\n\n", 1)[0].split())
            description = first_paragraph.split(". ", 1)[0].rstrip(".") + "." if doc else ""
            tools.append(
                {
                    "name": tool.__name__,
                    "title": tool_title(tool.__name__),
                    "category": metadata.category or "",
                    "risk_category": metadata.risk_category,
                    "requires_approval": metadata.requires_approval,
                    "description": description,
                    "params": describe_params(tool),
                }
            )
        return {"tools": tools}

    return router
