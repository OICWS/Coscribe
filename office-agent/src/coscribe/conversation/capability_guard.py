"""Two switches of Settings › Capabilities, held here: "files" (coscribe's own tools create and
change files) and "artifacts" (it makes Docs, designs and dashboards, which exist to be opened in
the app). A tool stays in the agent's list either way, since the provider caches that list
(decision 0001); with its switch off the call is refused and the model reads why. The same
question is asked before a person is asked to approve the call, so nobody approves a write that
would then be refused.

What is not held: a script or a command writes what it likes inside its folders, and each has its
own switch. An artifact that already exists can still be changed."""

from __future__ import annotations

import dataclasses
import functools
import inspect
import re
from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from coscribe_dashboard import is_dashboard

from ..config import Settings
from ..runtime import Agent, ToolMetadata, get_tool_metadata
from ..tools import (
    Capabilities,
    PluginSwitches,
    SkillInventory,
    WorkspaceScope,
    build_browser_tools,
    load_builtin_skills,
)
from .design_canvas import is_canvas

if TYPE_CHECKING:
    from .approvals import ApprovalHost

_FILE_CATEGORIES = frozenset({"filesystem", "documents"})

_FILES_OFF = (
    "Creating and editing files is turned off on this computer (Settings › Capabilities), so "
    "nothing was written. Give the person what you would have written in the conversation, and "
    "tell them they can turn it on there."
)
_ARTIFACTS_OFF = (
    "Artifacts are turned off on this computer (Settings › Capabilities), so this {kind} was not "
    "made. Answer in the conversation instead; if the person asked for a file to keep, write a "
    "Word, Excel or PowerPoint file. Tell them they can turn artifacts on there."
)
_PLUGIN_OFF = (
    "The {plugin} plugin is turned off on this computer (Settings › Plugins), so this tool did "
    "not run. Do the work another way if one fits, and tell the person they can turn the plugin "
    "on there."
)
_DOC_MARKER = re.compile(r"^coscribe:\s*doc\s*$", re.IGNORECASE | re.MULTILINE)


class TurnedOff(ValueError):
    """A tool was called whose switch is off in Settings › Capabilities; the model reads why."""


def writes_files(metadata: ToolMetadata) -> bool:
    return metadata.risk_category == "WRITE_LOCAL" and metadata.category in _FILE_CATEGORIES


def tool_refusal(
    host: ApprovalHost, name: str, args: dict[str, Any], writers: Collection[str]
) -> tuple[Literal["capability_off", "delegate_active"], str] | None:
    """Check before asking for approval. A handoff keeps the child's own approvals intact."""
    held = plugin_refusal(name, host.enabled_skill_names, host.settings)
    if held:
        return "capability_off", held
    metadata = host.tool_catalog().get(name)
    if metadata is None:
        return None
    held = capability_refusal(host.settings.state_dir, name, metadata, args, host.workspace_scope)
    if held:
        return "capability_off", held
    # Commands and delegates don't declare a complete list of future file targets.
    if writers and (
        writes_files(metadata) or metadata.risk_category == "EXEC" or name == "DownloadImage"
    ):
        return "delegate_active", (
            f"Task {next(iter(writers))} is still working in the background. Nothing was changed. "
            "Answer the follow-up now and wait for its report before making changes."
        )
    return None


def _front_matter(content: str) -> str:
    lines = content.splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    for end, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return "\n".join(lines[1:end])
    return ""


def _artifact_kind(path: str, content: str) -> str | None:
    """What kind of artifact writing `content` to `path` would make, None for a plain file."""
    suffix = Path(path).suffix.lower()
    if is_canvas(path):
        return "design"
    if suffix == ".md" and _DOC_MARKER.search(_front_matter(content)):
        return "Doc"
    if suffix in (".html", ".htm") and is_dashboard(content.encode("utf-8", "replace")):
        return "dashboard"
    return None


def _exists(scope: Callable[[], WorkspaceScope], path: str) -> bool:
    try:
        return scope().resolve(path).is_file()
    except (OSError, ValueError, PermissionError):
        return False


def capability_refusal(
    state_dir: Path,
    name: str,
    metadata: ToolMetadata,
    args: Mapping[str, Any],
    scope: Callable[[], WorkspaceScope],
) -> str | None:
    """Why this call may not run, None when it may. `scope` gives the conversation's folders as
    they are now, to see whether a path is already a file: a change to an artifact made earlier
    goes through."""
    if not writes_files(metadata):
        return None
    allowed = Capabilities(state_dir).get()
    if not allowed["files"]:
        return _FILES_OFF
    if allowed["artifacts"] or name != "Write":
        return None
    path, content = args.get("path"), args.get("content")
    if not isinstance(path, str) or not isinstance(content, str):
        return None
    kind = _artifact_kind(path, content)
    if kind is None or _exists(scope, path):
        return None
    return _ARTIFACTS_OFF.format(kind=kind)


def held_plugin_tools(enabled_skills: set[str], settings: Settings | None = None) -> dict[str, str]:
    """The built-in tools whose plugin is off, each with its plugin's name. A plugin is off when
    none of its skills is on (Settings › Plugins switches them together)."""
    plugins: dict[str, tuple[set[str], bool]] = {}
    selected = None
    if settings and (settings.state_dir / "skill-sources.json").is_file():
        selected = SkillInventory(settings.skills_dir, settings.state_dir).selected
    for skill in load_builtin_skills():
        if skill.plugin and skill.builtin_tools():
            tools, on = plugins.get(skill.plugin, (set(), False))
            plugins[skill.plugin] = (
                tools | set(skill.builtin_tools()),
                on
                or (
                    skill.name in enabled_skills
                    and (selected is None or selected.get(skill.name) == skill)
                ),
            )
    if (
        settings
        and settings.browser_host_token
        and not PluginSwitches(settings.state_dir).enabled("browser")
    ):
        plugins["Browser"] = ({t.__name__ for t in build_browser_tools("__settings__")}, False)
    return {tool: plugin for plugin, (tools, on) in plugins.items() if not on for tool in tools}


def plugin_refusal(
    name: str, enabled_skills: set[str], settings: Settings | None = None
) -> str | None:
    """Why this tool may not run, None when its plugin is on or it belongs to none."""
    plugin = held_plugin_tools(enabled_skills, settings).get(name)
    return None if plugin is None else _PLUGIN_OFF.format(plugin=plugin)


def _held(tool: Callable[..., Any], check: Callable[[Mapping[str, Any]], None]) -> Any:
    signature = inspect.signature(tool)

    def arguments(args: tuple[Any, ...], kwargs: dict[str, Any]) -> Mapping[str, Any]:
        return signature.bind_partial(*args, **kwargs).arguments

    if inspect.iscoroutinefunction(tool):

        @functools.wraps(tool)
        async def held_async(*args: Any, **kwargs: Any) -> Any:
            check(arguments(args, kwargs))
            return await tool(*args, **kwargs)

        return held_async

    @functools.wraps(tool)
    def held(*args: Any, **kwargs: Any) -> Any:
        check(arguments(args, kwargs))
        return tool(*args, **kwargs)

    return held


def hold_to_capabilities(
    agent: Agent, state_dir: Path, scope: Callable[[], WorkspaceScope]
) -> Agent:
    """The agent with each file-writing tool refusing while its switch is off. A tool keeps its
    name, signature, docstring and metadata, so its schema is the same."""

    def guard(tool: Callable[..., Any]) -> Any:
        metadata = get_tool_metadata(tool)
        if not callable(tool) or not writes_files(metadata):
            return tool
        name = getattr(tool, "__name__", "")

        def check(args: Mapping[str, Any]) -> None:
            refusal = capability_refusal(state_dir, name, metadata, args, scope)
            if refusal is not None:
                raise TurnedOff(refusal)

        return _held(tool, check)

    return dataclasses.replace(agent, tools=[guard(tool) for tool in agent.tools])


def hold_to_plugins(
    agent: Agent, enabled_skills: set[str], settings: Settings | None = None
) -> Agent:
    """The agent with each built-in tool of a switched-off plugin refusing. It stays in the list
    with its schema, as a file tool held by its switch does; where the tools are searched for,
    it is also left out of discovery for chat, delegated agents and workflows."""
    held = held_plugin_tools(enabled_skills, settings)

    def guard(tool: Callable[..., Any]) -> Any:
        plugin = held.get(getattr(tool, "__name__", ""))
        if plugin is None or not callable(tool):
            return tool

        def check(args: Mapping[str, Any]) -> None:
            raise TurnedOff(_PLUGIN_OFF.format(plugin=plugin))

        wrapped = _held(tool, check)
        wrapped.__coscribe_plugin_off__ = True
        return wrapped

    return dataclasses.replace(agent, tools=[guard(tool) for tool in agent.tools])
