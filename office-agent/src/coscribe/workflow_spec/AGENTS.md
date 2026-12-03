# workflow_spec: what a workflow is, validated, and the references between its steps

## Purpose
Owns the definition of a workflow (`spec.py`: the step kinds, `parse_workflow`, the checks that
every reference points at an earlier step, `workflow_error`), how a reference or a condition
is read (`refs.py`) and what a run's inputs take (`inputs.py`: their kinds, relative dates). Pure data and string handling with no I/O, so `tools` (the schedule store
validates a workflow before saving it) and `workflows` (which runs it) both use it and neither
imports the other. Does not own running a workflow, what it may touch or drafting one: those are
`workflows`.

## Public interface
Definition: `Workflow`, `WorkflowInput`, `parse_workflow`, `workflow_error`, `walk`, `Placed`, `step_output`,
`Step`, `ToolStep`, `ScriptStep`, `LLMStep`, `AgentStep`, `CheckStep`, `ApprovalStep`, `BranchStep`,
`ChoiceStep`, `LoopStep`, `OutputField`, `AGENT_REPORT_FIELD`, `child_lists`,
`raw_child_lists` (the same for a stored step's JSON), `current_shape` (a stored workflow as written now), `step_references`, `choose_arm` (which path a
branch or choice takes). Inputs (decision 0031): `input_values`, `input_value`, `default_value`, `resolve_date`, `RELATIVE_DATES`. Steps that pause the run (decision 0033): `AskStep`, `AskField`, `WaitStep`. What a task remembers (decision 0034): `MemoryEntry`, `RememberStep`, `memory_value` (what a value keeps, by its type) and `remembered_values` (what a run reads as `memory.<name>`, `run.started_at` and `run.date`). A step that runs another task (decision 0035): `RunTaskStep`, `MAX_TASK_DEPTH`, `task_results` (what a run of a workflow gives the task that runs it). A step that runs lanes at the same time (decision 0036): `ParallelStep`, `Lane`. The task's autonomy setting (decision 0030): `TASK_AUTONOMY_LEVELS`. Failure handling (decision 0032): `failure_policy`, `MAX_RETRY_WAIT`, `FAILURE` (the name the steps run because of a failure read it by). References: `resolve`, `evaluate`, `conditions_hold`, `render_text`, `render_value`. Import these from
`coscribe.workflow_spec`, not a submodule.

## Depends on
`coscribe.tool_titles` (a tool's current id, for a workflow saved before a rename).

## Invariants
- It imports no LangChain, no agent and no tool (import contract "A fixed workflow run never
  reaches an autonomous agent"). An agent step (decision 0028) is data here: what it may call and
  touch, and the fields it returns.
- A reference is a lookup, never an expression: nothing in `refs.py` evaluates code.
- Steps are capped (`MAX_STEPS`, `MAX_NESTING`, `MAX_LOOP_ITEMS`, `MAX_LANES`, `MAX_AGENT_STEPS`) so a saved
  workflow stays small and an agent step's run stays bounded.
- An agent step needs `version: 2`; a version 1 workflow behaves as when it was saved.

## Tests
`tests/test_workflow_spec.py`; the engine, permission, drafting and test-run tests use it too.

## Verify by hand
Saving a workflow with a mistaken reference in the scheduled-task editor and reading the message.

## Reviewed
2026-10-18 (first card).
