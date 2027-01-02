"""Core serializable types for the agent runtime: ToolMetadata (risk
classification every tool, built-in or MCP, carries -- reused as-is by
runtime_lg, see runtime_lg/agent.py) and Agent (the declarative agent
definition coordinator.py builds).

This module used to also hold RunResult/RunState/RunStep (a full run's
message history + execution trace, serializable for the old runtime's
FileStateStore persistence) -- deleted as dead code once runtime_lg's own
checkpointer-backed persistence became the only real state-persistence
path left running. See runtime_lg/README.md's "audit + delete old
runtime" section.

Design is modeled on aisuite's `agents` module (see ARCHITECTURE.md).
"""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from .effects import Effect, delete_effects, recorded_replies

# ROADMAP.md's Phase 4 risk taxonomy, replacing the old plain "low/medium/
# high" risk_level + independently-set requires_approval bool: a tool's
# *kind* of risk now determines whether it gets gated, rather than two
# separate, driftable axes needing to agree with each other by hand at
# every one of this package's ~25 tool_metadata(...) call sites.
#
# READ: no side effects, whether the data read is local (Read) or
#   external (WebSearch, SearchImages -- reaching out to the internet
#   isn't itself a side effect, since nothing is written anywhere).
# WRITE_LOCAL: side effects confined to this machine (Write,
#   WritePresentation, TaskCreate, ...).
# EXEC: arbitrary code execution -- RunPython/RunNode (see
#   tools/exec/scripts.py's docstring for the "no sandbox, the approval prompt
#   IS the safety mechanism" posture this implies). Real tools exist here
#   today -- this was added deliberately for the pptx skill work, reversing
#   the earlier "decided against" stance an older draft of this taxonomy's
#   own planning doc still described; not a hypothetical placeholder.
# EXTERNAL: side effects that reach outside this machine -- any MCP tool
#   (an arbitrary, opaque external server; runtime_lg/mcp.py classifies
#   every one this way, since coscribe can't introspect what a given MCP
#   tool actually does) and DownloadImage (fetches attacker-influenceable
#   content from an arbitrary URL, distinct in kind from a pure local
#   write). Gated tighter than WRITE_LOCAL once Phase 4's unattended/
#   selfwake work lands (not yet -- today both are gated identically).
ToolRiskCategory = Literal["READ", "WRITE_LOCAL", "EXEC", "EXTERNAL"]

# Every category except READ has a real side effect worth a human's eyes
# on it first -- this is the single source of truth requires_approval now
# derives from, instead of being set (and capable of silently drifting
# out of sync with risk_category) independently per tool.
_CATEGORIES_REQUIRING_APPROVAL: frozenset[ToolRiskCategory] = frozenset(
    {"WRITE_LOCAL", "EXEC", "EXTERNAL"}
)


@dataclass
class ToolMetadata:
    """Risk classification attached to a tool, used to gate execution."""

    risk_category: ToolRiskCategory = "READ"
    category: str | None = None
    description: str | None = None
    # Called on its own in a step, the tool's result is the end of the turn: no model call follows.
    ends_turn: bool = False
    # Text the tool appends to a result that must stay in front of the model for the rest of the
    # conversation; compaction and the clearing of old results put it back (runtime_lg).
    standing_note: str | None = None
    # The guard needs the reader’s snapshot without another read after its lock is released.
    observed_revision: Callable[[Path], bytes | None] | None = field(
        default=None, repr=False, compare=False
    )

    keep_conflict: Callable[[Path, bytes, dict[str, Any]], None] | None = field(
        default=None, repr=False, compare=False
    )

    @staticmethod
    def delete_effects(state: Path, thread: str) -> None:
        """Remove the approved calls belonging to a deleted conversation."""
        delete_effects(state, thread)

    # Every reply a resumed turn could still be given in place of running its call again.
    recorded_replies = staticmethod(recorded_replies)

    def claim_effect(
        self,
        state: Path,
        thread: str,
        call_id: str,
        name: str,
        arguments: dict[str, Any],
        *,
        reply_id: str | None = None,
    ) -> Effect:
        """Reserve execution only after the host has authorized this call."""
        if self.risk_category == "READ":
            raise ValueError("Reads do not have effect records")
        return Effect.claim(state, thread, call_id, name, arguments, reply_id=reply_id)

    @property
    def requires_approval(self) -> bool:
        return self.risk_category in _CATEGORIES_REQUIRING_APPROVAL


TOOL_METADATA_ATTR = "__coscribe_tool_metadata__"


def tool_metadata(
    func: Callable[..., Any],
    *,
    risk_category: ToolRiskCategory = "READ",
    category: str | None = None,
    description: str | None = None,
    ends_turn: bool = False,
    name: str | None = None,
    standing_note: str | None = None,
) -> Callable[..., Any]:
    """Attach a ToolMetadata to a callable, returning it unchanged (for use as a wrapper).

    `name` is the id the model calls the tool by, when it is not the function's name: a
    PascalCase id such as `Glob` (decision 0063) would break Python's naming as a `def`."""
    if name is not None:
        func.__name__ = name
    setattr(
        func,
        TOOL_METADATA_ATTR,
        ToolMetadata(
            risk_category=risk_category,
            category=category,
            description=description,
            ends_turn=ends_turn,
            standing_note=standing_note,
        ),
    )
    return func


def get_tool_metadata(func: Callable[..., Any]) -> ToolMetadata:
    return getattr(func, TOOL_METADATA_ATTR, ToolMetadata())


@dataclass(kw_only=True)
class Agent:
    """Declarative agent definition: identity, model, prompt, and available tools."""

    name: str
    model: str
    instructions: str | None = None
    tools: list[Callable[..., Any]] = field(default_factory=list)
    model_settings: dict[str, Any] = field(default_factory=dict)


# Which agent a tool call runs for: "" for the conversation's own, a sub-agent's own key for
# a child. Sub-agents share the parent's tool callables, so a tool that says something only
# once (a note on the first read) keys that by this, or a child would never hear it.
current_agent: ContextVar[str] = ContextVar("coscribe_current_agent", default="")
# A saved workflow's tool step: the person approved its arguments when saving it, so it may
# change a file no model in the run has read.
SAVED_STEP = "saved-step"
