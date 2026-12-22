"""What a conversation has done so far, for the side panel: the files it
produced (Outputs) and the files, tools, skills and connectors it drew on
(Context). Derived from the checkpointed messages rather than recorded as
calls happen, so it covers the whole thread -- including runs nobody
watched -- and can't drift from what actually ran."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from ..runtime import ToolMetadata
from ..runtime_lg import CheckpointConversations
from ..tool_titles import current_tool_name, tool_title
from ..tools import ScheduledTriggerStore, WorkspaceScope, parse_run_thread_id
from ..workflow_spec import raw_child_lists
from .file_moves import FileMoves, Followed, path_key

if TYPE_CHECKING:
    from .session import ChatSessionLG

FORKED_ACTIVITY = "coscribe_forked_activity"

_OUTPUT_RISKS = frozenset({"WRITE_LOCAL", "EXTERNAL"})
# Arguments naming a file the call reads, whichever tool takes them.
_INPUT_PATH_ARGS = ("source_path", "template_path", "image_path", "audio_path")
_SCRIPT_TOOLS = frozenset({"RunPython", "RunNode"})
_FILE_REPORTING_TOOLS = _SCRIPT_TOOLS | {"SaveConnectorFile"}
_SKILL_TOOLS = frozenset({"Skill", "ReadSkillFile"})
# Plumbing the model uses on nearly every turn -- listing them as "tools
# used" would bury the ones that say something about the work.
_UNLISTED_TOOLS = frozenset(
    {"TaskCreate", "TaskUpdate", "TaskList", "AskUserQuestion", "AnswerQuestion"}
)

# Opening a file hands it to whatever the OS associates with it, so only
# document/media types are offered -- a script or executable a run wrote
# must never be one click from running.
OPENABLE_EXTENSIONS = frozenset(
    {
        ".doc", ".docx", ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".pdf",
        ".txt", ".md", ".json", ".png", ".jpg", ".jpeg", ".gif", ".webp",
        ".svg", ".mp3", ".wav", ".mp4",
    }
)  # fmt: skip


def _succeeded_calls(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    """Every tool call that ran without error, in order, each with its
    result text -- a rejected or failed call changed nothing."""
    results = {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
    calls = []
    for message in messages:
        if not isinstance(message, AIMessage):
            continue
        for call in message.tool_calls:
            result = results.get(call.get("id") or "")
            if result is None or result.status == "error":
                continue
            calls.append(
                {
                    # A call checkpointed before its tool was renamed (decision 0063).
                    "name": current_tool_name(call["name"]),
                    "args": call["args"],
                    "result": result.content,
                    "inherited": bool(result.response_metadata.get(FORKED_ACTIVITY)),
                    "at": CheckpointConversations.called_at(result),
                }
            )
    return calls


def _lines_removed(result: Any) -> int:
    try:
        parsed = json.loads(result) if isinstance(result, str) else result
    except ValueError:
        return 0
    removed = parsed.get("lines_removed") if isinstance(parsed, dict) else None
    return removed if isinstance(removed, int) else 0


def _presentation_sources(call: dict[str, Any], scope: WorkspaceScope) -> set[str]:
    folder = call["args"].get("pages_dir")
    if current_tool_name(call["name"]) != "BuildPresentation" or not isinstance(folder, str):
        return set()
    try:
        raw = call["result"]
        report = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return set()
    pages = report.get("pages") if isinstance(report, dict) else None
    return (
        {
            entry["absolute_path"]
            for page in pages
            if isinstance(page, dict)
            and isinstance(name := page.get("page"), str)
            and name.lower().endswith(".svg")
            and (entry := _file_entry(scope, str(Path(folder) / name))) is not None
        }
        if isinstance(pages, list)
        else set()
    )


def _script_files(result: Any) -> list[str]:
    try:
        parsed = json.loads(result) if isinstance(result, str) else None
    except ValueError:
        return []
    written = parsed.get("files_written") if isinstance(parsed, dict) else None
    return [p for p in written if isinstance(p, str)] if isinstance(written, list) else []


# Folders a working process leaves its checks in: not something the person
# asked for, so not listed among what the conversation produced.
_SCRATCH_FOLDERS = frozenset({"qa", "tmp", "temp", "scratch", "__pycache__", "node_modules"})


def _written_whole(call: dict[str, Any], metadata: ToolMetadata | None) -> list[str]:
    """The files a call replaced whole: what a script reports writing, or the path a write_ or
    build_ tool was given."""
    name, path = call["name"], call["args"].get("path")
    if name in _FILE_REPORTING_TOOLS:
        return _script_files(call["result"])
    whole = metadata is not None and metadata.risk_category in _OUTPUT_RISKS
    return [path] if whole and _writes_whole(name) and isinstance(path, str) else []


def _writes_whole(name: str) -> bool:
    # By the title, which old ids share with new ones (decision 0063): `write_pptx` and
    # `WritePresentation`.
    return tool_title(name).startswith(("Write", "Build"))


def _is_scratch(relative: str) -> bool:
    parts = Path(relative.replace("\\", "/")).parts[:-1]
    # `_qa` is the same working folder as `qa`.
    return any(
        part.lower().strip("_-") in _SCRATCH_FOLDERS or part.startswith(".") for part in parts
    )


def _file_entry(scope: WorkspaceScope, path: str) -> dict[str, Any] | None:
    try:
        resolved = scope.resolve(path)
    except (PermissionError, OSError, ValueError):
        return None
    try:
        info = resolved.stat()
    except OSError:
        info = None
    if info is not None and not stat.S_ISREG(info.st_mode):
        return None
    return {
        "path": scope.relative(resolved),
        "absolute_path": str(resolved),
        "name": resolved.name,
        "exists": info is not None,
        "openable": resolved.suffix.lower() in OPENABLE_EXTENSIONS,
        "modified_at": datetime.fromtimestamp(info.st_mtime).isoformat() if info else None,
        "size": info.st_size if info else None,
    }


def _next_action(previous: str | None, touch: str) -> str:
    if touch == "read":
        return previous or "read"
    if previous is None and touch == "write":
        return "created"
    return "created" if previous == "created" else "edited"


def _file_actions(
    scope: WorkspaceScope, touches: list[tuple[str, str, bool]]
) -> tuple[dict[str, str], dict[str, str], dict[str, dict[str, Any]], list[str]]:
    actions: dict[str, str] = {}
    local_actions: dict[str, str] = {}
    inherited_paths: set[str] = set()
    first_touch: dict[str, str] = {}
    entries: dict[str, dict[str, Any]] = {}
    last_touched: list[str] = []
    for path, touch, inherited in touches:
        entry = _file_entry(scope, path)
        if entry is None:
            continue
        key = entry["absolute_path"]
        entries[key] = entry
        last_touched.append(key)
        first_touch.setdefault(key, touch)
        previous = actions.get(key)
        actions[key] = _next_action(previous, touch)
        if inherited:
            inherited_paths.add(key)
        else:
            local_previous = local_actions.get(key)
            if local_previous is None and key in inherited_paths:
                local_previous = "read"
            local_actions[key] = _next_action(local_previous, touch)
    for key in inherited_paths:
        entries[key].update(inherited=True, conversation_action=local_actions.get(key))
    return actions, first_touch, entries, last_touched


def _attached_files(messages: list[BaseMessage], scope: WorkspaceScope) -> list[dict[str, Any]]:
    files = []
    for path, inherited in CheckpointConversations.attachments(messages, scope).items():
        entry = _file_entry(scope, path)
        if entry is not None and entry["exists"]:
            entry["inherited"] = inherited
            files.append(entry)
    return files


def _touched(call: dict[str, Any], metadata: ToolMetadata | None) -> list[tuple[str, str]]:
    """The files a call read, edited or wrote whole, by the paths it gave or reported."""
    name, args = call["name"], call["args"]
    touches: list[tuple[str, str]] = []
    if name in _FILE_REPORTING_TOOLS:
        touches.extend((p, "write") for p in _script_files(call["result"]))
    path = args.get("path")
    if isinstance(path, str) and path:
        if metadata is None or metadata.risk_category not in _OUTPUT_RISKS:
            touches.append((path, "read"))
        elif _writes_whole(name) and _lines_removed(call["result"]) == 0:
            touches.append((path, "write"))
        else:
            touches.append((path, "edit"))
    if name == "SendUserFile":
        # A file sent as it was, untouched, is still the result the notices lead with.
        sent = args.get("paths")
        touches.extend((p, "read") for p in sent or () if isinstance(p, str) and p)
    touches.extend((a, "read") for k in _INPUT_PATH_ARGS if isinstance(a := args.get(k), str) and a)
    return touches


def summarize_activity(
    messages: list[BaseMessage],
    catalog: dict[str, ToolMetadata],
    scope: WorkspaceScope,
    moves: FileMoves | None = None,
) -> dict[str, Any]:
    followed = Followed(moves.rows() if moves else [], scope)
    touches: list[tuple[str, str, bool]] = []
    # Paths a call wrote whole (a script, or a write_/build_ tool, over what was there): their
    # content is what coscribe made, whether or not the file existed before.
    written_whole: set[str] = set()
    presentation_sources: set[str] = set()
    connector_downloads: set[str] = set()
    tool_counts: dict[str, int] = {}
    connectors: dict[str, dict[str, int]] = {}
    skills: list[str] = []

    for call in _succeeded_calls(messages):
        presentation_sources.update(_presentation_sources(call, scope))
        name, args, inherited = call["name"], call["args"], call["inherited"]
        follow = followed.since(call["at"])
        metadata = catalog.get(name)
        category = metadata.category if metadata is not None else None
        if name in _SKILL_TOOLS:
            skill = args.get("name")
            if isinstance(skill, str) and skill not in skills:
                skills.append(skill)
            continue
        if category is not None and category.startswith("mcp:"):
            server_tools = connectors.setdefault(category.removeprefix("mcp:"), {})
            server_tools[name] = server_tools.get(name, 0) + 1
            continue
        if name not in _UNLISTED_TOOLS:
            tool_counts[name] = tool_counts.get(name, 0) + 1
        if name == "SaveConnectorFile":
            connector_downloads.update(follow(p) for p in _script_files(call["result"]))
        written_whole.update(follow(p) for p in _written_whole(call, metadata))
        touches.extend((follow(p), touch, inherited) for p, touch in _touched(call, metadata))

    actions, first_touch, entries, last_touched = _file_actions(scope, touches)
    whole_keys = {
        entry["absolute_path"]
        for p in written_whole
        if (entry := _file_entry(scope, p)) is not None
    }
    download_keys = {
        entry["absolute_path"]
        for p in connector_downloads
        if (entry := _file_entry(scope, p)) is not None
    }
    # A missing file we didn't first read was an intermediate the assistant cleaned up.
    outputs = [
        {
            **entries[key],
            "action": actions[key],
            "rewritten": actions[key] == "created" or key in whole_keys,
            **({"presentation_source": True} if key in presentation_sources else {}),
            **({"connector_download": True} if key in download_keys else {}),
        }
        for key in dict.fromkeys(reversed(last_touched))
        if actions[key] != "read"
        and not _is_scratch(entries[key]["path"])
        and (entries[key]["exists"] or first_touch[key] == "read")
    ]
    references = [
        {**entries[key], "action": "read"}
        for key in dict.fromkeys(last_touched)  # in the order first read
        if actions[key] == "read" and entries[key]["exists"]
    ]

    return {
        "outputs": outputs,
        "references": references,
        "attachments": _attached_files(messages, scope),
        "tools": [{"name": n, "count": c} for n, c in tool_counts.items()],
        "connectors": [
            {"server": server, "tools": [{"name": n, "count": c} for n, c in used.items()]}
            for server, used in connectors.items()
        ],
        "skills": skills,
        "renamed": followed.renamed,
    }


def open_in_os(path: Path, *, reveal: bool) -> None:
    """Open with the default app, or show it in the file manager. Raises
    OSError (FileNotFoundError when there's no opener, e.g. a headless
    Linux box)."""
    if sys.platform == "win32":
        if reveal:
            # Explorer parses its own command line: given the list form, a path with a space
            # becomes one quoted "/select,..." argument, which it ignores and opens Documents.
            subprocess.Popen(f'explorer /select,"{path}"')
        else:
            os.startfile(path)  # type: ignore[attr-defined]  # noqa: S606 -- Windows-only
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)] if reveal else ["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path.parent if reveal else path)])


def _all_steps(steps: list[Any]) -> list[dict[str, Any]]:
    """Every step dict of a stored workflow, branches' and loops' included."""
    found: list[dict[str, Any]] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        found.append(step)
        for children in raw_child_lists(step):
            found.extend(_all_steps(children))
    return found


def recorded_run_files(run: Any, scope: WorkspaceScope | None) -> list[dict[str, Any]] | None:
    if run.file_inputs is None:
        return None
    files: dict[str, dict[str, Any]] = {}

    def add(path: str, action: str) -> None:
        entry = files.get(path)
        if entry is None:
            entry = (_file_entry(scope, path) if scope is not None else None) or {
                "path": path,
                "absolute_path": path,
                "name": Path(path).name,
                "exists": False,
                "openable": False,
                "modified_at": None,
            }
            files[path] = {**entry, "action": action}
        elif entry["action"] == "input" or (entry["action"] != "created" and action != "read"):
            entry["action"] = action

    for path in run.file_inputs:
        add(path, "input")
    for record in run.steps:
        for observed in record.get("file_activity", []):
            add(observed["path"], observed["action"])
    return list(files.values())


def summarize_workflow_run(
    workflow: dict[str, Any],
    run: Any,
    catalog: dict[str, ToolMetadata],
    scope: WorkspaceScope,
) -> dict[str, Any]:
    """The same shape as summarize_activity, for a workflow run -- whose
    thread holds no conversation to read, but whose step records say what
    each step did."""
    # One record per step per loop pass; each pass that ran counts.
    every = [*workflow.get("steps", []), *workflow.get("after_failure", [])]
    steps = {step.get("id"): step for step in _all_steps(every)}
    output_paths: list[str] = []
    tool_counts: dict[str, int] = {}
    connectors: dict[str, dict[str, int]] = {}
    for record in run.steps:
        step = steps.get(record.get("step_id"))
        if step is None or record.get("status") != "done":
            continue
        if step.get("kind") == "script":
            tool_counts["RunPython"] = tool_counts.get("RunPython", 0) + 1
            continue
        if step.get("kind") != "tool":
            continue
        name = current_tool_name(step.get("tool", ""))
        metadata = catalog.get(name)
        category = metadata.category if metadata is not None else None
        if category is not None and category.startswith("mcp:"):
            server_tools = connectors.setdefault(category.removeprefix("mcp:"), {})
            server_tools[name] = server_tools.get(name, 0) + 1
            continue
        tool_counts[name] = tool_counts.get(name, 0) + 1
        output = record.get("output")
        if (
            metadata is not None
            and metadata.risk_category in _OUTPUT_RISKS
            and isinstance(output, dict)
            and isinstance(output.get("path"), str)
            and output["path"] not in output_paths
        ):
            output_paths.append(output["path"])

    outputs = [e for p in reversed(output_paths) if (e := _file_entry(scope, p)) is not None]
    given = run.inputs or {}
    references = []
    for spec in workflow.get("inputs", []):
        value = given.get(spec.get("name"), spec.get("default"))
        if spec.get("type") == "file" and isinstance(value, str) and value:
            entry = _file_entry(scope, value)
            if entry is not None and entry["exists"]:
                references.append(entry)
    return {
        "outputs": outputs,
        "references": references,
        "tools": [{"name": n, "count": c} for n, c in tool_counts.items()],
        "connectors": [
            {"server": server, "tools": [{"name": n, "count": c} for n, c in used.items()]}
            for server, used in connectors.items()
        ],
        "skills": [],
    }


async def query_activity(
    session: ChatSessionLG, review_scope: Callable[[WorkspaceScope], WorkspaceScope | None] | None
) -> dict[str, Any]:
    catalog = session.tool_catalog()
    parsed = parse_run_thread_id(session.thread_id)
    if parsed is not None:
        trigger = ScheduledTriggerStore(session.settings.state_dir).load(parsed[0])
        run = trigger.find_run(parsed[1]) if trigger is not None else None
        if trigger is not None and trigger.workflow is not None and run is not None:
            scope = session.history_scope()
            if scope is None:
                return {
                    **summarize_activity([], catalog, session.workspace_scope()),
                    "run_files": [],
                    "folders": [],
                }
            activity = summarize_workflow_run(trigger.workflow, run, catalog, scope)
            if review_scope is not None:
                activity["run_files"] = recorded_run_files(run, review_scope(scope))
            return activity
    view = await CheckpointConversations.current(session.lg_agent, session.config)
    scope = session.history_scope()
    # Activity resolves each file independently and ignores failed calls. An out-of-scope
    # attempt must not hide the successful writes in the same turn.
    messages = view.messages if scope else []
    folders = session._assembly.shown_folders() if scope else []
    return {
        **summarize_activity(
            messages,
            catalog,
            scope or session.workspace_scope(),
            FileMoves(session.settings.state_dir),
        ),
        "folders": folders,
    }


async def renamed_away(session: ChatSessionLG, path: Path) -> bool:
    """Whether the file this conversation knew at `path` was renamed, and what is there now is
    none of its own (another of its files may have been renamed to that path)."""
    if not FileMoves(session.settings.state_dir).left(path):
        return False
    activity = await session.get_activity()
    own = (path_key(f["absolute_path"]) for f in activity["outputs"] + activity["references"])
    return path_key(path) in activity.get("renamed", {}) and path_key(path) not in own
