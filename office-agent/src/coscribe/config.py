"""Application settings, loaded from environment variables and .env."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from . import private_history

PermissionMode = Literal["manual", "accept-edits", "plan", "auto"]


# Checked against each vendor's model page on 2026-11-05. The model a person with only a key
# starts with, in the order keys are looked for: the vendor's own recommended start.
DEFAULT_MODELS = {
    "anthropic": ("ANTHROPIC_API_KEY", "claude-opus-5-5"),
    "openai": ("OPENAI_API_KEY", "gpt-6-astra"),
    "gemini": ("GEMINI_API_KEY", "gemini-flash-latest"),
}
def default_model_from_keys() -> str:
    for provider, (key_env, model) in DEFAULT_MODELS.items():
        if os.environ.get(key_env):
            return f"{provider}:{model}"
    return ""


def side_model_name(model: str, configured: str = "") -> str:
    """The model for a side job (Auto mode's reviewer, a conversation's title, the next-message
    suggestion, a scheduled task's one-line overview): the one picked in Settings, else `model`,
    which is the conversation's own model or, outside a conversation, `Settings.default_model`.
    Nothing is picked for the person: a cheaper model is their choice to make."""
    return configured.strip() or model


class Settings(BaseSettings):
    """Runtime configuration for coscribe.

    Provider API keys (ANTHROPIC_API_KEY, OPENAI_API_KEY, GEMINI_API_KEY, ...)
    are read directly by each provider's underlying SDK from the process
    environment, so they are intentionally not modeled here. `env_file`
    below only feeds *this class's own* `COSCRIBE_`-prefixed fields --
    it does not put unprefixed keys like GEMINI_API_KEY into the real
    process environment for those SDKs to see. cli.py's and web/app.py's
    entry points each call `dotenv.load_dotenv()` explicitly, before
    constructing Settings, to actually do that.
    """

    model_config = SettingsConfigDict(
        env_prefix="COSCRIBE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    default_model: str = Field(default_factory=default_model_from_keys)
    """Model for the Coordinator agent, as a "provider:model" string. Unset or empty, the first
    provider with a key gives its recommended model (`DEFAULT_MODELS`), so a person who only
    pasted a key needs no other setup."""

    default_effort: Literal["low", "medium", "high", "extra", "max", "ultra"] = "medium"
    """How hard a new conversation's model thinks; each model runs it as the nearest level it
    supports (runtime_lg/effort.py). The user changes it per conversation."""

    workspace_root: Path = Path("./workspace")
    """Directory the built-in file tools may read/write under."""

    extra_readable_dirs: Annotated[list[Path], NoDecode] = []
    """Directories outside workspace_root the built-in file tools (Glob/
    Read/Grep/Glob/...) may
    also read from -- e.g. your Downloads folder, so a file a browser-
    automation MCP server just downloaded doesn't need to be copied into the
    workspace first. Comma-separated in .env. Read-only: writing still fails
    here unless the same directory also appears in extra_writable_dirs.
    """

    extra_writable_dirs: Annotated[list[Path], NoDecode] = []
    """Same idea as extra_readable_dirs, but the file tools may also write
    here (Write/WriteDocument/write_xlsx/WritePresentation, creating or
    overwriting files) -- implicitly readable too, no need to list a
    directory in both. Comma-separated in .env. This is real write access
    outside the sandboxed workspace; only point it at directories you trust
    the Coordinator to modify.
    """

    extra_deletable_dirs: Annotated[list[Path], NoDecode] = []
    """Folders in extra_writable_dirs where the file tools may also delete files (to the Recycle
    Bin) and move or rename them; Settings lists such a folder under both keys. A folder only in
    extra_writable_dirs refuses deletes and renames.
    """

    state_dir: Path = Path(".coscribe/state")
    """Directory task/scheduled-task state and (via runtime_lg's own checkpointer)
    conversation history are persisted to."""

    mcp_config_path: Path | None = None
    """Path to a JSON file with a Claude-Desktop-style `mcpServers` map. Each
    server entry is validated by tools/mcp.py's own validator (command/args/env
    for stdio, or server_url/headers for http) -- a small vendored replacement
    for what used to be aisuite's MCP config schema, dropped for a real
    startup-time cost, see tools/mcp.py's docstring. Unset = no MCP servers
    connected.
    """

    providers_config_path: Path | None = None
    """Path to a JSON file with a {"providers": {name: {base_url, api_key,
    default_model}}} map -- user-added OpenAI-compatible LLM providers (e.g.
    DeepSeek, Kimi, GLM, or any other) beyond the built-in anthropic/openai/
    gemini ones. Unset = no custom providers.
    """

    exec_policy_path: Path | None = None
    """Path to a JSON file with a {"rules": [{"pattern", "decision",
    "justification"}]} list, deciding whether a RunPython/
    RunNode call can skip live approval -- see
    runtime_lg/exec_policy.py's own docstring for the rule shape and why
    this is a human-authored allowlist, not something Coscribe infers on
    its own. Unset = every call still asks, same as before this setting
    existed.
    """

    skills_dir: Path = Path("./skills")
    """Directory of Skill subdirectories, each with a SKILL.md (YAML frontmatter
    name+description, then markdown instructions -- same convention as Claude
    Code's skills). Auto-created like workspace_root; empty/missing = no skills.
    """

    custom_templates_dir: Path = Path("./templates")
    """Directory of user/deployment-local PowerPoint templates -- same shape
    as Coscribe's own bundled ones (a subdirectory per template, each with
    template.pptx + template.yaml), populated either by hand or by
    ExtractTemplate distilling one from a reference deck the user
    provides. Auto-created like workspace_root/skills_dir; empty/missing =
    no custom templates, just the bundled four.
    """

    memory_path: Path = Path("./MEMORY.md")
    """The user's global instructions, read into every conversation (distinct
    from a thread's own conversation history). Auto-created like workspace_root/skills_dir;
    empty/missing = none. Only the user writes to it (Settings); the model cannot.
    """

    hooks_config_path: Path | None = None
    """Path to a JSON file with lists of shell commands per lifecycle event
    -- see runtime/hooks.py's HOOK_EVENTS for the full, current set
    (PreToolUse, PostToolUse, SessionStart, SessionEnd, UserPromptSubmit,
    PreCompact, PostCompact, Interrupt). Each command receives a JSON
    payload on stdin describing the event; for PreToolUse, a nonzero exit
    denies the tool call (stderr becomes the reason shown to the model) --
    every other event is observational, a nonzero exit is only logged, never
    blocks whatever it's reporting on. Unset = no hooks. Hooks run arbitrary
    shell commands with your own permissions -- only point this at
    configuration you trust, same trust model as MCP server commands.
    """

    log_level: str = "INFO"

    auto_compact_threshold: float = 0.8
    """Fraction of the model's context window at which a thread would be
    automatically compacted after a turn completes, using the same
    summarize-then-collapse flow as the manual /compact command.

    Wired in via web/session.py's ChatSessionLG._build_lg_agent, which
    passes a `SummarizationMiddleware(trigger=("tokens", N))` to
    build_langgraph_agent, with N computed as
    `LLMClient.get_context_window(model) * auto_compact_threshold` -- not
    the middleware's own native `trigger=("fraction", X)` mode, which
    requires model-profile data unavailable for Gemini/custom-OpenAI-
    compatible providers (see runtime_lg/README.md's "max_turns and
    auto_compact_threshold" section for why). Only applies to the
    top-level conversation loop, same as the old runtime's
    maybe_auto_compact did -- Agent/ReviewWork's own sub-agents
    never ran it either. Manual /compact (web/session.py's
    _handle_compact) still works independently of this threshold.
    """

    max_turns: int | None = None
    """A cap on the model calls the main conversation makes for one user
    message; None, the default, is no cap. A person stops a reply that
    runs on, as in Claude Code and Codex, and a long task is not cut off
    part way (building an xlsx, a docx and a pptx with reviews took 61
    calls in one turn). Set `COSCRIBE_MAX_TURNS` in `.env` to have a turn
    end with a note at that many calls.

    Counted from the conversation's history (runtime_lg/agent.py's
    _TurnModelCallLimitMiddleware), so resuming after an approval doesn't
    reset it. A scheduled task's run follows its task's `max_steps`
    instead. Sub-agents have their own budget
    (subagents.SUBAGENT_MAX_STEPS) and ReviewWork its own reviewer cap;
    neither follows this setting.
    """

    default_permission_mode: PermissionMode = "auto"
    """The mode a new conversation starts in -- one of the mode pill's four.
    Auto, as in Claude Code: a reviewer model lets routine work run and
    stops risky actions. A scheduled task's run thread ignores this and
    follows the task's own approval setting."""

    allow_bypass_mode: bool = False
    """Offer Bypass mode on the mode pill: every gated tool call runs without asking anyone,
    held only by hooks, exec policy's forbidden rules, the workspace's deny and ask rules, a
    switched-off capability and the sandbox (decision 0062). Off by default."""

    auto_title_threads: bool = True
    """Name a conversation from its first exchange (a short model call in
    the background after the first finished turn), unless it already has
    a title. Off keeps the first message as the sidebar's label."""

    side_model: str = ""
    """The "provider:model" for side jobs: Auto mode's reviewer, a conversation's title, the
    suggested next message, a scheduled task's one-line overview. Empty uses the conversation's
    own model (`side_model_name`); a picked model that can't be reached falls back to it too."""

    prompt_suggestions: bool = True
    """After a finished turn, ask the model once for the message the person is
    most likely to send next and offer it in the message box. One extra short
    model call per turn."""

    save_offers: bool = True
    """After a turn of four or more steps that changed something, if the side model reads the
    job as one someone would do again, offer once per conversation to save it as a workflow or
    a skill. One short side-model call for such a turn."""

    folder_briefs: bool = True
    """Write a few sentences on what each of a conversation's folders holds, from its file names
    two levels deep (one short side-model call per folder, again when the names at its top
    change), and give them to the model with the folder's path."""

    background_agents: bool = True
    """Whether the model may start sub-agents that run in the background, in parallel with the
    conversation (`Agent` with `run_in_background`). Off, the argument stays in the schema (the
    tool list is cached by the provider) and a call with it answers that it is turned off."""

    paid_web_search_enabled: bool = True
    """Use a supported conversation model provider's own paid WebSearch before free engines.
    This does not change the separately existing WebFetch fallback."""

    archive_inactive_days: int | None = None
    """Conversations idle for this many days are archived when the sidebar lists them; None
    never archives. A conversation that is open in the server, so one with a turn or background
    work running, is left alone."""

    workflow_agent_executor: Literal["langgraph", "python"] = "langgraph"
    """Executor preference for new bounded scheduled read steps with a summary or typed fields."""

    defer_tools: bool = True
    """When True, only `coordinator.CORE_TOOL_NAMES` stay bound to the
    top-level conversation's model by default -- everything else (most
    of Coscribe's own 95 built-in tools, all MCP tools) is hidden until
    the model calls `ToolSearch(query)` to find it, and it runs the
    tool with `UseTool(name, arguments)`, so the tool list the provider
    caches never changes. See runtime_lg/
    tool_deferral.py's own module docstring for the full design and
    ROADMAP.md's Phase 8ap for the measured cost this addresses (~27k
    tokens of tool JSON schema alone, before this).

    On by default: connectors made it unaffordable to bind everything --
    a first "hello" with Playwright, Office 365 and a few more connected
    measured 393.8k tokens of context. The risk it trades against is a
    *capability regression*: a model that doesn't search for a tool it
    needed just silently doesn't use it. ToolSearch's own description
    carries an index of what's hidden (each group, a count, a few names)
    so the model knows what there is to search for. Wired in via web/session.py's
    ChatSessionLG._build_lg_agent, which passes this straight through to
    build_langgraph_agent's own `defer_tools`/`core_tool_names`
    parameters. Only applies to the top-level conversation loop --
    Agent's own sub-agent graphs already
    get an explicit, small, parent-chosen tool_names subset, so they
    have no version of this problem to solve.
    """

    code_module_enabled: bool = False
    """Whether a chat can hand programming tasks to the code module (Codex,
    code_runtime/) as a sub-agent. Off by default; the module downloads ~111 MB
    on first use and only works with models served over the Responses API."""


    code_model: str | None = None
    """The model Codex uses for a chat's code tasks ("provider:model"); unset,
    the chat's own model. Codex can't use every model the chat can (Claude and
    Gemini, for one), so it's set apart."""

    codex_wheel_url: str | None = None
    """Where to fetch the pinned Codex wheel instead of PyPI -- a mirror of
    the same file. Its pinned hashes still have to match."""

    browser_host_token: str | None = None
    """Set by the desktop app when it starts this server: the secret its
    built-in browser presents on /internal/browser-host. When set, the
    browser tools are offered and drive the tabs in the desktop app's
    Browser panel; unset (the plain web UI), they aren't offered at all."""

    webhook_port: int = 8790
    """The port the webhook listener takes on 127.0.0.1 while a task starts on events a program
    sends it (decision 0040). Fixed, unlike the server's own, so the address a program was given
    keeps working; 0 picks a free one (tests)."""

    wake_poll_seconds: int = 30
    """How often the web server checks for due WaitUntil/Wait/
    wake_on/WaitForEvent requests (tools/bookkeeping/selfwake.py) and resumes their
    threads, while the server process is running -- see
    runtime_lg/selfwake.py's poll_due_wakes, run from web/app.py's
    lifespan. Has no effect on the CLI's --check-wakes flag, which is a
    single one-shot poll meant for external cron/systemd instead."""

    @field_validator("default_model")
    @classmethod
    def _validate_default_model(cls, value: str) -> str:
        value = value or default_model_from_keys()
        # Empty means no provider yet: the app still starts, and the first provider added in
        # Settings > Providers becomes the default.
        if value and ":" not in value:
            raise ValueError(
                'default_model must be a "provider:model" string, '
                f'e.g. "anthropic:claude-sonnet-4-5" (got {value!r})'
            )
        return value

    @field_validator(
        "mcp_config_path",
        "hooks_config_path",
        "providers_config_path",
        "exec_policy_path",
        mode="before",
    )
    @classmethod
    def _blank_optional_path_is_unset(cls, value: object) -> object:
        # .env.example ships these two as present-but-blank (documenting the
        # variable without setting it); `cp .env.example .env` is the
        # documented setup step, so a blank string here is a real, common
        # case -- not just an edge case. Left alone, Path("") resolves to
        # Path(".") (the cwd), which then fails confusingly wherever the
        # path is opened as a file, rather than behaving like "unset".
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator(
        "extra_readable_dirs", "extra_writable_dirs", "extra_deletable_dirs", mode="before"
    )
    @classmethod
    def _comma_separated_paths(cls, value: object) -> object:
        # pydantic-settings would otherwise expect a JSON array string for a
        # list field from the environment -- everywhere else in this file
        # uses plain unquoted .env values, so match that convention instead:
        # comma-separated, blank/unset = empty list.
        if isinstance(value, str):
            return [entry.strip() for entry in value.split(",") if entry.strip()]
        return value

    def model_post_init(self, context: object) -> None:
        super().model_post_init(context)
        private_history.register(self.state_dir)

    def protected_paths(self) -> list[Path]:
        """The files and folders coscribe itself reads its settings, policies and state from. The
        model's file tools never write them, wherever the workspace sits (`.env` is the one the
        server loads from its working directory)."""
        configured = (
            self.state_dir,
            self.memory_path,
            self.mcp_config_path,
            self.hooks_config_path,
            self.providers_config_path,
            self.exec_policy_path,
        )
        return [Path(".env"), *(path for path in configured if path is not None)]

    def allowed_access(self, folder: Path) -> str | None:
        """How far Settings' Allowed folders let a workspace that uses `folder` reach it, or None
        when it isn't one of them (decision 0053)."""
        key = _folder_key(folder)
        for access, folders in (
            ("read-write-delete", self.extra_deletable_dirs),
            ("read-write", self.extra_writable_dirs),
            ("read", self.extra_readable_dirs),
        ):
            if any(_folder_key(f) == key for f in folders):
                return access
        return None

    def selected_access(self, folder: Path, extra: list[Path]) -> str | None:
        """The default for a task's own folder applies only while it is selected."""
        key = _folder_key(folder)
        if not any(_folder_key(f) == key for f in extra):
            return None
        return self.allowed_access(folder) or "read-write"

    def reach_of(self, extra: list[Path]) -> tuple[list[Path], list[Path], list[Path]]:
        """What a conversation's folders past its first give the file tools: (readable,
        writable, deletable). One of Settings' Allowed folders, which a workspace reaches only
        once it uses it, at the access set there; any other (a scheduled task's own) reads and
        writes."""
        levels = [(folder, self.allowed_access(folder) or "read-write") for folder in extra]
        writing = ("read-write", "read-write-delete")
        readable = [folder for folder, _ in levels]
        writable = [folder for folder, access in levels if access in writing]
        deletable = [folder for folder, access in levels if access == "read-write-delete"]
        return readable, writable, deletable


def _folder_key(folder: Path) -> str:
    """One spelling per folder (`~`, a link, `/` or `\\`, case on Windows), so a library entry
    and a workspace's copy of it always meet."""
    return os.path.normcase(str(Path(folder).expanduser().resolve()))
