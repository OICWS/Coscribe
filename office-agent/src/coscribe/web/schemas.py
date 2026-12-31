"""Request bodies of the server's routes."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ConfigUpdate(BaseModel):
    updates: dict[str, str]


class BrowserHostReply(BaseModel):
    id: str
    ok: bool
    result: dict[str, Any] | None = None
    error: str | None = None
    # Not the reply yet: the person is being asked about a site the step has come to.
    asking: bool = False


class SkillEnabledUpdate(BaseModel):
    enabled: bool


class PluginSourceAdd(BaseModel):
    address: str


class OpenFileRequest(BaseModel):
    path: str
    reveal: bool = False
    # The file at this path now, whoever put it there: what a file browser shows.
    current: bool = False


class FolderBriefRequest(BaseModel):
    path: str


class WorkspaceNotesAccept(BaseModel):
    path: str
    # Of the card the person answered.
    revision: str


class DocRestore(BaseModel):
    path: str
    # The version the editor holds, and the kept version to put back over it.
    version: str = Field(min_length=1, max_length=128)
    to: str = Field(min_length=1, max_length=128)


class DocExport(BaseModel):
    path: str
    version: str | None = Field(default=None, min_length=1, max_length=128)


class DocFileSave(BaseModel):
    path: str
    # The file version the editor read: a save over a newer file is refused.
    version: str = Field(min_length=1, max_length=128)
    edits: list[Any] = Field(max_length=2_000)


class DraftReplace(BaseModel):
    op: Literal["replace"]
    index: int = Field(ge=0)
    expected: str
    text: str


class DraftInsert(BaseModel):
    op: Literal["insert"]
    after: int = Field(ge=-1)
    anchor: str | None = Field(default=None, alias="afterText")
    text: str


class DraftDelete(BaseModel):
    op: Literal["delete"]
    index: int = Field(ge=0)
    expected: str


class DraftIdentity(BaseModel):
    path: str
    id: UUID
    sequence: int = Field(ge=0, le=2**53 - 1)
    version: str = Field(min_length=1, max_length=128)


class SlideDraftEdit(BaseModel):
    index: int = Field(ge=0)
    text: str = Field(max_length=400_000)
    target: int | None = Field(default=None, ge=0)


class SlideDraftSave(DraftIdentity):
    fingerprint: str | None = Field(
        default=None, pattern=r"^(?:[0-9a-f]{64}|unknown)$", exclude_if=lambda value: value is None
    )
    edits: list[SlideDraftEdit] = Field(max_length=1)


class DocDraftSave(DraftIdentity):
    edits: list[DraftReplace | DraftInsert | DraftDelete] = Field(max_length=2_000)


class DocCommentNew(BaseModel):
    path: str
    # The block the comment is on, by its index in the read the editor holds.
    block: int = Field(ge=0, le=100_000)
    # That block's text in the same read: another window may have moved the blocks since.
    block_text: str | None = None
    text: str = Field(min_length=1, max_length=4000)
    # The words of the block the comment was made on, when it was made on some.
    quote: str = Field(default="", max_length=1000)
    sent: bool = False


class DocCommentReply(BaseModel):
    path: str
    text: str = Field(min_length=1, max_length=4000)
    # The reply carries coscribe's answer to a comment sent to it, rather than the user's words.
    from_coscribe: bool = False


class DocCommentState(BaseModel):
    path: str
    # Each is set only when sent: resolve or reopen, and mark as sent to coscribe.
    resolved: bool | None = None
    sent: bool | None = None


class DocCommentText(BaseModel):
    path: str
    text: str = Field(min_length=1, max_length=4000)


class SlideCommentNew(BaseModel):
    path: str
    slide: str
    x: float
    y: float
    element: str
    text: str = Field(min_length=1, max_length=4000)
    sent: bool = False


class SlideCommentReply(BaseModel):
    path: str
    text: str = Field(min_length=1, max_length=4000)
    # The reply carries coscribe's answer to a comment sent to it, rather than the user's words.
    from_coscribe: bool = False


class SlideCommentState(BaseModel):
    path: str
    resolved: bool


class SlideSave(BaseModel):
    removed_ids: list[str] = Field(default_factory=list, max_length=400)
    path: str
    source: str = Field(min_length=1, max_length=400_000)
    # The slide's version as the editor read it: a save over a newer file is refused.
    version: str = Field(min_length=1, max_length=128)


class SlideIconSave(BaseModel, extra="forbid"):
    path: str
    version: str = Field(min_length=1, max_length=128)
    revision: str = Field(min_length=64, max_length=64)
    key: str = Field(min_length=1)
    action: Literal["move", "tint", "delete"]
    x: float | None = Field(default=None, allow_inf_nan=False)
    y: float | None = Field(default=None, allow_inf_nan=False)
    color: str | None = None


class SlideArrange(BaseModel):
    path: str
    # A client predating this guard must see a conflict, never an unguarded write.
    version: str = Field(default="", max_length=128)
    action: Literal["insert", "duplicate", "move", "delete"]
    # The slide acted on; for "insert", the one the new slide follows (-1: first).
    index: int = Field(ge=-1, le=10_000)
    # "move": where the slide goes.
    to: int = Field(default=0, ge=0, le=10_000)
    # "insert": the new slide's section.
    source: str = Field(default="<section></section>", max_length=400_000)


class SlideHistoryStep(BaseModel):
    path: str
    version: str = Field(default="", max_length=128)
    action: Literal["undo", "redo", "discard"]


class MemoryUpdate(BaseModel):
    content: str


class MCPServerUpdate(BaseModel):
    name: str
    # Exactly one of command (local, stdio) or server_url (remote,
    # streamable_http) -- validate_mcp_config enforces the XOR, this model
    # just carries both possible shapes. headers is server_url's
    # equivalent of env, masked/secret-stored the same way on the read/
    # write paths below.
    command: str | None = None
    args: list[str] = []
    env: dict[str, str] = {}
    server_url: str | None = None
    headers: dict[str, str] = {}
    # "oauth": sign in through the server's own browser page; no headers.
    auth: str | None = None
    # With "oauth": the app registered with the service (see
    # runtime_lg/mcp_oauth.py) to sign in with, instead of a registration.
    oauth_app: str | None = None


class OAuthAppCredentials(BaseModel):
    client_id: str
    client_secret: str | None = None


class OAuthAppImport(BaseModel):
    apps: dict[str, OAuthAppCredentials]


class MCPVersionBump(BaseModel):
    package: str
    version: str


class WebhookKey(BaseModel):
    """Read a "webhook" task's key, or replace it (decision 0040)."""

    new: bool = False


class WebhookSample(BaseModel):
    """Keep a "webhook" task's next event as its sample instead of running it (decision 0040)."""

    waiting: bool


class ConnectorCheck(BaseModel):
    """A connector tool asked once from the task form (decision 0039)."""

    tool: str
    args: dict[str, Any] = {}
    # The person confirmed a tool its connector doesn't mark read-only.
    trust_unmarked: bool = False


class ConnectorPermissionsUpdate(BaseModel):
    tools: dict[str, str]


class ArtifactRename(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class ArtifactShow(BaseModel):
    reveal: bool = False


class ThreadRename(BaseModel):
    title: str


class ThreadSearch(BaseModel):
    query: str = Field(max_length=200, pattern=r"\S")
    thread_ids: list[str]


class ThreadFork(BaseModel):
    title: str


class CompactThreshold(BaseModel):
    percent: int | None = Field(strict=True, ge=30, le=99)


class ThreadMetaPatch(BaseModel):
    # None leaves it; "" takes the conversation out of its group.
    group: str | None = None
    archived: bool | None = None
    closed_outputs: dict[str, str] | None = None


class GroupRename(BaseModel):
    name: str


class ScheduledTaskCreate(BaseModel):
    name: str
    kind: str
    at: str
    prompt: str = ""
    weekday: int | None = None
    day_of_month: int | None = None
    start_date: str | None = None
    model: str | None = None
    approval_mode: str = "manual"
    # None keeps the task's own number (150 for a new task).
    max_steps: int | None = None
    notes_enabled: bool = True
    browser_viewport: dict[str, Any] | None = None
    workflow: dict[str, Any] | None = None
    environment: str | None = None
    # For an "every" or "folder" kind: {"minutes"} or {"folder", "pattern", "input"}.
    watch: dict[str, Any] | None = None
    # The conversation draft this task was saved from, and that
    # conversation, if any.
    from_draft: str | None = None
    from_thread: str | None = None


class InvestigateRequest(BaseModel):
    # None: the default model.
    model: str | None = None


class RunNowRequest(BaseModel):
    inputs: dict[str, Any] | None = None


class WorkflowDraftRequest(BaseModel):
    name: str = ""


class SideChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=20_000)


class SideChatRequest(BaseModel):
    """The side chat so far, ending with the person's question; the server keeps none of it."""

    messages: list[SideChatMessage] = Field(min_length=1, max_length=100)


class FailedTurnExport(BaseModel):
    """The turn the person picked, by its start time, and what they chose to write about it."""

    started: str
    asked: str = ""
    went_wrong: str = ""


class WindowCrash(BaseModel):
    """What the crash screen caught. Only its type and places in Coscribe's own code are kept."""

    name: str
    stack: str = ""


class ProblemReport(BaseModel):
    """A report on the app itself, for the person to read and save (decision 0102)."""

    # The person's own words about what happened.
    words: str = ""
    # Look at this computer again rather than repeat the last answers of `/doctor`.
    check: bool = False
    crash: WindowCrash | None = None


class WorkflowCheck(BaseModel):
    workflow: dict[str, Any]


class PermissionsRequest(BaseModel):
    workflow: dict[str, Any]
    # An earlier version, to say what this one adds.
    previous: dict[str, Any] | None = None
    # A saved task, whose runs may have been allowed more since.
    trigger_id: str | None = None
    # With a task: compare against its saved workflow.
    against_saved: bool = False


class WorkflowAnswer(BaseModel):
    approved: bool
    pause_id: str | None = None
    note: str = ""
    # An ask step's answers, a pick's as the places of the items picked (decision 0033).
    values: dict[str, Any] | None = None


class WorkflowRetry(BaseModel):
    # None: the step the run failed at (or, after a crash, wherever it stopped).
    step_id: str | None = None


class TaskNotesUpdate(BaseModel):
    notes: str


class TaskMemoryUpdate(BaseModel):
    # Blank forgets the value, so the next run reads the starting one.
    value: Any = None


ProviderFormat = Literal["chat_completions", "responses", "azure"]


class ProviderHeader(BaseModel):
    name: str
    # "{session_id}" in it becomes the conversation's own id when a request goes out.
    value: str


class ProviderUpdate(BaseModel):
    name: str
    # Blank for a built-in (anthropic/openai/gemini) -- their SDKs don't take
    # one, only custom OpenAI-compatible providers need it.
    base_url: str = ""
    api_key: str
    default_model: str = ""
    # The models turned on; blank with a blank default_model keeps the saved ones.
    models: list[str] = []
    api_format: ProviderFormat | None = None
    api_version: str | None = None
    # None keeps the saved ones; [] removes them.
    extra_headers: list[ProviderHeader] | None = None


class ProviderModelsRequest(BaseModel):
    name: str = ""
    base_url: str = ""
    # Blank uses the key already saved for `name`.
    api_key: str = ""
    api_format: ProviderFormat | None = None
    # None uses the ones saved for `name`.
    extra_headers: list[ProviderHeader] | None = None


class ProviderTestRequest(ProviderModelsRequest):
    model: str
    api_version: str = ""


class ProviderTestResult(BaseModel):
    error: str | None


class ProxyUpdate(BaseModel):
    mode: Literal["system", "manual", "none"]
    address: str = ""
    bypass: str = ""
    username: str = ""
    # None keeps the saved password; "" removes it.
    password: str | None = None


class ScriptEnvPackageInstall(BaseModel):
    package: str


class CommandSandboxSetup(BaseModel):
    # "unelevated" needs no administrator and holds less (decision 0022).
    mode: Literal["elevated", "unelevated"] = "elevated"


class ScriptEnvInterpreterUpdate(BaseModel):
    path: str  # blank clears the override, reverting to auto-detection
