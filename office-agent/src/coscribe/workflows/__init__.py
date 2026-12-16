"""Scheduled workflows. Only the legacy executor needs a graph installation."""

from importlib.util import find_spec
from typing import TYPE_CHECKING

from ..workflow_spec import (
    BranchStep,
    ChoiceStep,
    LoopStep,
    Workflow,
    parse_workflow,
    walk,
    workflow_error,
)
from .agent_step import (
    SUB_AGENT_TOOL,
    AgentCall,
    AgentDecision,
    AgentOutput,
    AgentReply,
    AgentRequest,
    AgentRunner,
)
from .catalog import describe_params, tool_description
from .connector_value import ask_connector
from .heal_revision import heal_fixes, heals_to_revise
from .pdf_check import PdfCheck
from .permissions import (
    allowed_to_run,
    brings_outside_content,
    called_permissions,
    granted_by,
    sites_in,
    summarize,
    untrusted_agent_steps,
)
from .preflight import WorkflowNotRunnable
from .report import run_report
from .run_state import RunState
from .scheduled import drive_scheduled
from .step_work import StepContext, StepRecord
from .step_write import edit_write, write_check

if TYPE_CHECKING or find_spec("langgraph") is not None:
    from .added_steps import added_fix
    from .budget import run_budget
    from .engine import RunOutcome, WorkflowRun
    from .overview import write_overview
    from .pause_steps import answer_problem, paused_at, wake_due
    from .run_task import TaskSource
    from .solidify import (
        DraftFailed,
        WorkflowDraft,
        callable_tasks,
        draft_workflow,
        revise_workflow,
    )
    from .testing import output_files, run_test, uses_browser

__all__ = [
    "PdfCheck",
    "drive_scheduled",
    "AgentCall",
    "AgentDecision",
    "AgentOutput",
    "AgentReply",
    "AgentRequest",
    "AgentRunner",
    "BranchStep",
    "ChoiceStep",
    "DraftFailed",
    "LoopStep",
    "RunOutcome",
    "RunState",
    "SUB_AGENT_TOOL",
    "StepContext",
    "StepRecord",
    "TaskSource",
    "Workflow",
    "WorkflowDraft",
    "WorkflowNotRunnable",
    "WorkflowRun",
    "allowed_to_run",
    "answer_problem",
    "brings_outside_content",
    "callable_tasks",
    "called_permissions",
    "ask_connector",
    "describe_params",
    "draft_workflow",
    "granted_by",
    "added_fix",
    "heal_fixes",
    "heals_to_revise",
    "output_files",
    "parse_workflow",
    "paused_at",
    "revise_workflow",
    "run_budget",
    "run_report",
    "run_test",
    "sites_in",
    "summarize",
    "tool_description",
    "untrusted_agent_steps",
    "uses_browser",
    "wake_due",
    "walk",
    "workflow_error",
    "write_check",
    "edit_write",
    "write_overview",
]

if not TYPE_CHECKING and find_spec("langgraph") is None:
    __all__ = [name for name in __all__ if name in globals()]
