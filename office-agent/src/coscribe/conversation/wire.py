"""The chat WebSocket's messages, one TypedDict per `type`.

This is the per-thread chat socket (`/ws/{thread_id}`); the browser panel's socket and the
desktop shell's background-event stream speak their own protocols. The server sends plain
dicts, so this module is the one place their shape is written down: `tests/wire_check.py`
validates every payload the test suite sends against it, and a field renamed in
`session.py` without a change here fails a test. A new event is added here first, then sent.

Stdlib only: `conversation` must not import FastAPI or pydantic. A docstring on a
TypedDict says what the message means; keep the types to what a TypeScript
interface can say (str, bool, int, float, None, list, dict, Literal, unions and
other TypedDicts).
"""

from typing import Any, Literal, NotRequired, TypedDict, get_args, get_type_hints

# ---------------------------------------------------------------------------
# Server -> client
# ---------------------------------------------------------------------------

# How hard the model thinks (runtime_lg/effort.py LEVELS; a test keeps the two equal).
Effort = Literal["low", "medium", "high", "extra", "max", "ultra"]

# Why a call went to a person rather than being decided without one: the one rule that sent it
# there, so a count of these says which rule makes the most cards.
AskReason = Literal[
    # A command runs as the person, or in a sandbox that still reads their files (decision 0022).
    "command_unsandboxed",
    # A sandboxed command whose network is on could send what it reads out (decision 0022).
    "command_online",
    "workspace_rule",
    # Auto mode's reviewer blocked several in a row and handed the choice back.
    "auto_review_blocked",
    "auto_review_no_answer",
    # The approval mode in force approves this risk tier only with a person: Normal mode,
    # Accept Edits beyond a local edit, or a scheduled run's saved tier.
    "approval_mode",
]


class StateEvent(TypedDict):
    """The conversation's settings, sent on connect and after each change."""

    type: Literal["state"]
    plan_mode: bool
    accept_edits: bool
    # A reviewer model decides risky calls instead of the user.
    auto_mode: bool
    # Every gated call runs without asking; offered only while Settings allows it (decision 0062).
    bypass_mode: bool
    allow_bypass_mode: bool
    model: str
    effort: Effort
    # The model's own level that `effort` runs as (`xhigh` for extra, for example); None when the
    # model takes no effort setting.
    effort_runs_as: str | None
    # The model's own levels, lowest first, which the effort picker offers (`xhigh` and `max` keep
    # their names); None when the model takes no effort setting or its levels are not known.
    effort_levels: list[str] | None
    context_window: int
    # Skills offered in this thread's instructions: the global on/off set, re-read at
    # the start of every turn.
    enabled_skills: list[str]
    # The thread's main folder; a thread with no folders falls back to the server's
    # default workspace.
    workspace_root: str
    # Whether workspace_root is a folder this conversation chose, not the default.
    workspace_explicit: bool
    # The folders this conversation works in, the main one first; empty while it uses
    # the default workspace.
    folders: list[str]
    # The id of the environment this conversation uses ("default" for Default).
    environment: str
    workspace_update: NotRequired[dict[str, str] | None]
    # The connected connectors' tool names.
    connector_tools: list[str]
    # Only on the state sent right after connecting, or after a Stop that found no turn:
    # whether a turn is running on this thread (typically a scheduled run), so the page
    # shows it as running, or stops waiting for one that is not.
    turn_in_flight: NotRequired[bool]
    # With turn_in_flight: when that turn started, in ms since the epoch, so a page that opens
    # mid-turn times it from there.
    turn_started_at: NotRequired[float]


class UserEntry(TypedDict):
    kind: Literal["user"]
    text: str
    images: NotRequired[list[str]]
    # Workspace paths of the files sent with the message: shown as cards, not as text.
    files: NotRequired[list[str]]
    # When it was sent, ISO 8601 in UTC; absent for a message from before it was recorded.
    sent_at: NotRequired[str]


class SteerEntry(TypedDict):
    """A note the user added while a reply was being worked on."""

    kind: Literal["steer"]
    text: str
    images: NotRequired[list[str]]
    files: NotRequired[list[str]]
    sent_at: NotRequired[str]


class AgentEntry(TypedDict):
    kind: Literal["agent"]
    text: str
    # Model completion time in UTC. Older replies have no timestamp.
    sent_at: NotRequired[str]


class ToolEntry(TypedDict):
    kind: Literal["tool"]
    tool_name: str
    arguments: dict[str, Any]
    result: Any
    # True iff the tool's Python body raised (the checkpointed ToolMessage's status).
    is_error: bool


class SystemEntry(TypedDict):
    kind: Literal["system"]
    text: str


HistoryEntry = UserEntry | SteerEntry | AgentEntry | ToolEntry | SystemEntry


class HistoryEvent(TypedDict):
    """The thread's checkpointed messages, replayed once after connecting."""

    type: Literal["history"]
    entries: list[HistoryEntry]
    # Whether the checkpoint starts with a compaction note, i.e. whether
    # load_older_messages has anything to find.
    has_older: bool
    older_entries: NotRequired[list[HistoryEntry]]


class OlderMessagesEvent(TypedDict):
    """Answer to load_older_messages: one whole pre-/compact epoch. `has_more` is a
    "try again" hint, true whenever this call found a batch; an empty `entries` is
    the one unambiguous "nothing earlier"."""

    type: Literal["older_messages"]
    entries: list[HistoryEntry]
    has_more: bool


class AgentDeltaEvent(TypedDict):
    type: Literal["agent_delta"]
    text: str


class DocDraftBlock(TypedDict):
    index: int
    kind: str
    text: str


class DocDraftEvent(TypedDict):
    type: Literal["doc_draft"]
    id: str
    path: str
    new: bool
    blocks: list[DocDraftBlock]


class DocDraftFinishedEvent(TypedDict):
    type: Literal["doc_draft_finished"]
    id: str
    path: str
    committed: bool


class ToolStartedEvent(TypedDict):
    """A call about to run; its tool_result follows. Not sent for a call waiting on
    approval (approval_required shows that one)."""

    type: Literal["tool_started"]
    tool_name: str
    arguments: dict[str, Any]


class ToolResultEvent(TypedDict):
    type: Literal["tool_result"]
    tool_name: str
    # The call's own arguments, taken from the preceding AIMessage's tool_calls.
    arguments: dict[str, Any]
    result: Any
    # True iff the tool's Python body raised; not inferred from `result`.
    is_error: bool


class ApprovalRequiredEvent(TypedDict):
    type: Literal["approval_required"]
    id: str
    tool_name: str
    arguments: dict[str, Any]
    # Bare filenames under GET /api/previews/: a before/after render of the one
    # document edit this approval gates. Null when that does not apply.
    before_preview: str | None
    after_preview: str | None
    # Why auto mode handed this one to the user.
    reviewer_note: str | None
    # The rule that sent this call to a person.
    asked_because: AskReason
    # The words of the card's "allow similar in this chat" button; None when it has none.
    allow_similar: str | None
    # Set when a sub-agent is the one asking: the Background tasks panel shows it,
    # not the chat.
    subagent_id: NotRequired[str]
    subagent: NotRequired[str]


class SubAgentsChangedEvent(TypedDict):
    """A sub-agent of this conversation started, progressed, asked for approval or
    finished."""

    type: Literal["subagents_changed"]
    task_id: str
    status: str


class BackgroundTasksChangedEvent(TypedDict):
    """A background script of this conversation started or ended."""

    type: Literal["background_tasks_changed"]
    task_id: str
    status: str


class PlanReadyEvent(TypedDict):
    """In plan mode, the model's finished plan, for the user to approve or send
    back."""

    type: Literal["plan_ready"]
    id: str
    plan: str


class QuestionOption(TypedDict):
    label: str
    # "" when the option has none.
    description: str
    recommended: bool


class QuestionSpec(TypedDict):
    question: str
    header: str
    options: list[QuestionOption]
    multi_select: bool


class QuestionRequiredEvent(TypedDict):
    """Remember's question, answered with question_response. AskUserQuestion doesn't send
    this: its card is drawn from the tool call itself (decision 0060)."""

    type: Literal["question_required"]
    id: str
    questions: list[QuestionSpec]


class FolderAccessRequiredEvent(TypedDict):
    """RequestFolderAccess: the model needs a folder outside the workspace. Answered with
    question_response's `answer`: "allow:<access>" (Allowed folders, every workspace),
    "chat:<access>" (this conversation only), "workspace" (save there instead) or "deny"."""

    type: Literal["folder_access_required"]
    id: str
    folder: str
    # What the model asked for; the card presets the access to match.
    access: Literal["read", "write"]
    reason: str


class PackageInstallRequiredEvent(TypedDict):
    """InstallPackage: a script needs a package missing from coscribe's environment for
    `runtime`. Answered with question_response's `answer`: "install", or anything else to
    decline; package_install_finished follows an install."""

    type: Literal["package_install_required"]
    id: str
    runtime: Literal["python", "node"]
    # As the model asked, with any version; `name` is the package alone.
    package: str
    name: str
    reason: str
    # Set when another version is installed and the model asked for a different one.
    installed_version: str | None


class PackageInstallFinishedEvent(TypedDict):
    """The install the person allowed on a package_install_required card has ended."""

    type: Literal["package_install_finished"]
    id: str
    installed: bool
    version: NotRequired[str | None]
    error: NotRequired[str]


class ScheduledRunStartedEvent(TypedDict):
    """A scheduled run just started on this thread; `text` is the run's prompt (it
    never came from this tab, so there is no local echo)."""

    type: Literal["scheduled_run_started"]
    text: str


class WorkflowCheck(TypedDict):
    """One condition of a check step (or an approval's `when`)."""

    held: bool
    left: Any
    right: Any


class WorkflowPermission(TypedDict):
    """A waiting step asking to be allowed a folder or site, or for the person to sign in."""

    kind: Literal["folder", "site", "sign_in"]
    target: str
    message: str


class WorkflowAgentCall(TypedDict):
    tool: str
    args: Any
    # Older saved runs predate this field.
    asked_because: NotRequired[
        Literal["workflow_tool", "workflow_scope", "workflow_confirm", "approval_mode"]
    ]


class WorkflowAddedSteps(TypedDict):
    """The steps a run added for a failed step (decision 0042), each as a workflow step's JSON."""

    why: str
    steps: list[dict[str, Any]]


class WorkflowAgentActivity(TypedDict):
    """An agent step's work: what it used once it ends, or the call waiting for a person."""

    tool_calls: NotRequired[int]
    tokens: NotRequired[int]
    cached_tokens: NotRequired[int]
    tools_used: NotRequired[list[str]]
    # The sub-agents a high or full step started (decision 0051); counted in the numbers above.
    sub_agents: NotRequired[int]
    pending: NotRequired[WorkflowAgentCall]
    added: NotRequired[WorkflowAddedSteps]


class WorkflowAskChoice(TypedDict):
    """One item a pick offers: what it shows, and its place in the list."""

    label: str
    index: int


class WorkflowAskField(TypedDict):
    """One value an ask step waits for, with its default worked out for this run."""

    name: str
    label: str
    type: Literal["text", "number", "date", "choice", "yes_no", "file", "folder", "pick"]
    options: list[str]
    default: Any
    required: bool
    # A pick's items.
    items: NotRequired[list[WorkflowAskChoice]]


class WorkflowPause(TypedDict):
    """What a waiting ask or wait step is waiting for (decision 0033), or a step asking whether
    the run's models may use more tokens (decision 0043). `until`: when an ask stops waiting for
    an answer, or when a wait ends; None while it waits for as long as it takes."""

    kind: Literal["ask", "wait", "tokens"]
    until: str | None
    # An ask's.
    fields: NotRequired[list[WorkflowAskField]]
    on_timeout: NotRequired[Literal["defaults", "fail"]]
    # A wait for a file: where it looks.
    path: NotRequired[str]
    # Tokens: whether the step's agent or the whole run used its share, and how many new tokens.
    scope: NotRequired[Literal["step", "run"]]
    used: NotRequired[int]


class WorkflowStepRecord(TypedDict):
    """One step of one workflow run (`workflows.engine.StepRecord.to_dict()`)."""

    step_id: str
    status: Literal["pending", "running", "done", "failed", "skipped", "waiting"]
    started_at: str | None
    finished_at: str | None
    output: Any
    error: str | None
    checks: list[WorkflowCheck] | None
    # What the person who answered an approval step wrote.
    note: str | None
    # Which pass of each loop around the step this is, outermost first; empty outside
    # loops.
    iteration: list[int]
    permission: WorkflowPermission | None
    agent: WorkflowAgentActivity | None
    # How many times it was tried, retries included (decision 0032); absent on older runs.
    attempts: NotRequired[int]
    # A failure that didn't stop the run: the step was skipped, steps ran in its place, or its
    # loop skipped the item.
    recovered: NotRequired[Literal["skipped", "fallback", "item_skipped", "added"] | None]
    # An ask or wait step waiting, and what for; absent on older runs.
    pause: NotRequired[WorkflowPause | None]


class WorkflowStepEvent(TypedDict):
    """One step of a workflow run on this thread started, finished, failed or began
    waiting."""

    type: Literal["workflow_step"]
    run_id: str
    record: WorkflowStepRecord


class WorkflowTestProgressEvent(TypedDict):
    """A step of a TestWorkflow run started or ended; `done` of `total` steps have
    finished."""

    type: Literal["workflow_test_progress"]
    tool_call_id: str
    step: str
    status: str
    done: int
    total: int
    record: NotRequired[WorkflowStepRecord]


class TaskDraft(TypedDict):
    """CreateScheduledTask's arguments as the model drafted them, or for
    EditScheduledTask the whole task as it would be saved. Nothing is saved until
    the user reviews it."""

    name: NotRequired[str]
    kind: NotRequired[str]
    at: NotRequired[str]
    prompt: NotRequired[str]
    weekday: NotRequired[int | None]
    day_of_month: NotRequired[int | None]
    start_date: NotRequired[str | None]
    model: NotRequired[str | None]
    approval_mode: NotRequired[str]
    # Set when this is a change to a saved task: which saved task, and which fields
    # change.
    trigger_id: NotRequired[str]
    changed: NotRequired[list[str]]


class TaskDraftRequiredEvent(TypedDict):
    """Answered with question_response."""

    type: Literal["task_draft_required"]
    id: str
    draft: TaskDraft


class UsageEvent(TypedDict):
    type: Literal["usage"]
    total_tokens: int
    # The three cache fields are present only when the provider reported prompt-cache
    # stats for this call; absent, not zero, when nothing was reported.
    cache_read_tokens: NotRequired[int]
    input_tokens: NotRequired[int]
    cache_hit_rate: NotRequired[float]


class TasksChangedEvent(TypedDict):
    type: Literal["tasks_changed"]


class TurnStartedEvent(TypedDict):
    """The server started a turn of its own (a background sub-agent reporting how it
    ended) with `text` as the turn's message."""

    type: Literal["turn_started"]
    text: str


class ThreadTitledEvent(TypedDict):
    """The conversation got a title from its first exchange."""

    type: Literal["thread_titled"]
    title: str


class PromptSuggestionEvent(TypedDict):
    """The message the person is most likely to send next, for the message box."""

    type: Literal["prompt_suggestion"]
    text: str


class SaveOfferEvent(TypedDict):
    """A turn did a job someone would do again: offer to save it as a workflow or a skill.
    `steps` is how many steps the turn took, `name` a short name for the job."""

    type: Literal["save_offer"]
    steps: int
    name: str


class ErrorEvent(TypedDict):
    type: Literal["error"]
    message: str


class AgentMessageEvent(TypedDict):
    """A chat bubble from the assistant: the final answer to a turn, and also the
    /create-skill curator's questions and previews."""

    type: Literal["agent_message"]
    text: str


class CompactedEvent(TypedDict):
    type: Literal["compacted"]
    before: int
    after: int
    elapsed_ms: int
    tokens_saved: NotRequired[int]
    automatic: NotRequired[bool]
    retained_user_turns: NotRequired[int]


class ClearedEvent(TypedDict):
    type: Literal["cleared"]


class RewoundEvent(TypedDict):
    """Confirms a rewind_message truncation happened."""

    type: Literal["rewound"]
    index: int


class SkillSavedEvent(TypedDict):
    """/create-skill's success confirmation. `slug` is the skill's directory name and
    its /<slug> force-load token."""

    type: Literal["skill_saved"]
    name: str
    slug: str


class SteersDeliveredEvent(TypedDict):
    """Notes the user added mid-turn, now read by the model."""

    type: Literal["steers_delivered"]
    ids: list[str]
    sent_at_by_id: NotRequired[dict[str, str]]


class SteersRequeuedEvent(TypedDict):
    """Notes the turn ended before reading: sent as the next message, `text`."""

    type: Literal["steers_requeued"]
    ids: list[str]
    text: str


ServerEvent = (
    StateEvent
    | HistoryEvent
    | OlderMessagesEvent
    | AgentDeltaEvent
    | DocDraftEvent
    | DocDraftFinishedEvent
    | ToolStartedEvent
    | ToolResultEvent
    | ApprovalRequiredEvent
    | SubAgentsChangedEvent
    | BackgroundTasksChangedEvent
    | PlanReadyEvent
    | QuestionRequiredEvent
    | FolderAccessRequiredEvent
    | PackageInstallRequiredEvent
    | PackageInstallFinishedEvent
    | ScheduledRunStartedEvent
    | WorkflowStepEvent
    | WorkflowTestProgressEvent
    | TaskDraftRequiredEvent
    | UsageEvent
    | TasksChangedEvent
    | TurnStartedEvent
    | ThreadTitledEvent
    | PromptSuggestionEvent
    | SaveOfferEvent
    | ErrorEvent
    | AgentMessageEvent
    | CompactedEvent
    | ClearedEvent
    | RewoundEvent
    | SkillSavedEvent
    | SteersDeliveredEvent
    | SteersRequeuedEvent
)

# ---------------------------------------------------------------------------
# Client -> server (parsed in web/routes/ws.py)
# ---------------------------------------------------------------------------


class UserMessageOut(TypedDict):
    """Slash commands are plain `text` here, parsed server-side. `images` are base64
    data URLs; uploaded files go through POST /api/upload instead."""

    type: Literal["user_message"]
    text: str
    images: NotRequired[list[str]]
    # The first message of a conversation started from the Artifacts page: what it is to make.
    artifact: NotRequired[Literal["docs", "slides", "design", "dashboard", "design-system"]]
    # With `artifact: "slides"`: the library design system the deck is to follow.
    design_system: NotRequired[str]


class EditMessageOut(TypedDict):
    """Edit an earlier user turn and regenerate from there. `index` is 0-based over
    the history's "user" entries. The same events a fresh user_message would produce
    follow; there is no dedicated confirmation."""

    type: Literal["edit_message"]
    index: int
    text: str
    images: NotRequired[list[str]]


class RewindMessageOut(TypedDict):
    """Truncate back to before the user turn at `index` without rerunning it;
    answered with `rewound`."""

    type: Literal["rewind_message"]
    index: int


class ApprovalResponseOut(TypedDict):
    type: Literal["approval_response"]
    id: str
    approved: bool
    # "task": allow this kind of action for the rest of the code task. "similar": allow calls
    # like this one for the rest of the conversation.
    scope: NotRequired[Literal["task", "similar"]]
    # Written in the chat while the card was open: the call is denied, the words go to the model.
    reply: NotRequired[str]


class PlanTaskEdit(TypedDict):
    """One step of a plan's task list as the person left it while reviewing the plan."""

    # The task's id when it was already on the list; absent for a step the person added.
    id: NotRequired[str]
    content: str


class QuestionAnswerOut(TypedDict):
    """Answer to a plan, a task draft or a folder access request."""

    type: Literal["question_response"]
    id: str
    answer: str
    # A plan only: the task list as the person edited it, in their order; absent when unchanged.
    tasks: NotRequired[list[PlanTaskEdit]]


class QuestionAnswersOut(TypedDict):
    """Remember's answers, one per question (a multi-select one's choices
    joined by ", ", null for a skipped one)."""

    type: Literal["question_response"]
    id: str
    answers: list[str | None]


class QuestionDismissedOut(TypedDict):
    """The user closed the questions."""

    type: Literal["question_response"]
    id: str
    dismissed: Literal[True]


class QuestionRepliedOut(TypedDict):
    """The user wrote in the chat instead of choosing: the text is their answer."""

    type: Literal["question_response"]
    id: str
    reply: str


QuestionResponseOut = (
    QuestionAnswerOut | QuestionAnswersOut | QuestionDismissedOut | QuestionRepliedOut
)


class StopOut(TypedDict):
    """Cooperative stop; also denies any pending approval."""

    type: Literal["stop"]


class SwitchModelOut(TypedDict):
    """`model` is a "provider:model" string; `effort`, when given, changes the level too (the
    model stays the same to change only the level). Answered with `state`, or `error` leaving
    both as they were."""

    type: Literal["switch_model"]
    model: str
    effort: NotRequired[Effort]


class SetEnvironmentOut(TypedDict):
    """Moves the conversation to another environment and into its folders, between turns.
    Answered with `state`, or `error` leaving it where it was."""

    type: Literal["set_environment"]
    environment: str
    revision: NotRequired[str]


class AddFolderOut(TypedDict):
    """One more folder, keeping the ones the conversation has. Kept in its environment; one on
    Default gets an environment of its own."""

    type: Literal["add_folder"]
    folder: str


class LoadOlderMessagesOut(TypedDict):
    """Reveals one more pre-/compact epoch; answered with `older_messages`."""

    type: Literal["load_older_messages"]


class SteerOut(TypedDict):
    """A note for the turn in progress: the model reads it, with its pictures (data URLs), before
    its next step. A null text takes the note back."""

    type: Literal["steer"]
    id: str
    text: str | None
    images: NotRequired[list[str]]


class DetachCommandOut(TypedDict):
    """The person lets a running script go on in the background: the tool call waiting on this
    script text returns at once and its process becomes a background task."""

    type: Literal["detach_command"]
    script: str


ClientMessage = (
    UserMessageOut
    | SteerOut
    | DetachCommandOut
    | EditMessageOut
    | RewindMessageOut
    | ApprovalResponseOut
    | QuestionAnswerOut
    | QuestionAnswersOut
    | QuestionDismissedOut
    | QuestionRepliedOut
    | StopOut
    | SwitchModelOut
    | SetEnvironmentOut
    | AddFolderOut
    | LoadOlderMessagesOut
)


def _by_type(union: Any) -> dict[str, list[Any]]:
    classes: dict[str, list[Any]] = {}
    for cls in get_args(union):
        (name,) = get_args(get_type_hints(cls)["type"])
        classes.setdefault(name, []).append(cls)
    return classes


# A `type` literal to the TypedDicts that carry it (several only for
# question_response, whose three shapes differ by key).
SERVER_EVENTS = _by_type(ServerEvent)
CLIENT_MESSAGES = _by_type(ClientMessage)
