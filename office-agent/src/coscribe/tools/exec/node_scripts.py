"""``RunNode`` -- the Node.js sibling of ``tools/exec/scripts.py``'s
``RunPython``, added specifically so the model can write real
``pptxgenjs`` generation scripts (custom shapes, multi-column layouts,
precise positioning, icons) when ``WritePresentation``'s fixed Title-and-Content/
Title-Only layouts can't express the slide being asked for -- the same
approach Anthropic's own pptx Skill uses.

Same safety posture as ``RunPython``, restated here rather than
just cross-referenced since it's the whole justification for this tool's
existence: the AppContainer where the machine passed the self-test, the
approval prompt showing the full script text, and the write guard of
``tools/exec/script_guard.py`` (Node's ``--permission``, when the installed Node
has it), a guard rail rather than a boundary -- and deliberately no
import/library allowlist (trivially bypassable, same reasoning as Claude
Code's own Bash tool). The one thing genuinely different from
``RunPython``: which packages the script can ``require()`` comes
from ``tools/exec/node_env.py``'s ``state_dir/node-env`` directory via the
``NODE_PATH`` environment variable, not a baked-in interpreter path --
see that module's docstring for why Node has no venv equivalent and how
this was verified before being relied on here.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ...runtime import tool_metadata
from .._files_written import snapshot_workspace, with_files_written
from .._output_truncation import truncate_script_output
from .._revisions import Revisions, ScriptOutputs
from .._workspace import WorkspaceScope
from . import _office_outputs
from .capabilities import require_capability
from .env_allowlist import child_env
from .isolation import Isolation, denied_note, for_scripts, new_scratch_dir
from .node_env import ensure_node_env
from .running import Detachable, run_to_end, timed_out_result
from .script_guard import (
    blocked_write,
    node_guard_args,
    refusal_note,
    suggested_folder,
    without_guard_warnings,
    writable_roots,
)

# Matches RunPython's own timeout constants exactly -- same
# already-battle-tested balance (120s default, 600s/10min hard cap), no
# reason for arbitrary-code-execution scripts to behave differently by
# language.
_DEFAULT_TIMEOUT = 120.0
_MAX_TIMEOUT = 600.0


def _run_node_script(
    workspace_root: Path,
    state_dir: Path,
    script: str,
    timeout: float,
    extra_writable: Sequence[Path] = (),
    session_env: Mapping[str, str] | None = None,
    detachable: Detachable | None = None,
    description: str = "",
    extra_readable: Sequence[Path] = (),
    revisions: Revisions | None = None,
) -> dict[str, object]:
    require_capability(state_dir, "scripts", detachable.thread_id if detachable else None)
    timeout = min(max(timeout, 1.0), _MAX_TIMEOUT)
    node_env_dir = ensure_node_env(state_dir)
    node = shutil.which("node") or "node"
    extra_writable = WorkspaceScope.allowed_extra_folders(extra_writable)
    extra_readable = WorkspaceScope.allowed_extra_folders(extra_readable)
    isolation = for_scripts(
        state_dir,
        writable=[workspace_root, *extra_writable],
        readable=extra_readable,
        runtime=(node_env_dir, Path(node).resolve().parent),
        thread_id=detachable.thread_id if detachable else None,
    )
    scratch_dir = new_scratch_dir(state_dir, "coscribe_node_")
    script_path = Isolation.script_inputs(scratch_dir) / "script.js"
    script_path.write_text(script, encoding="utf-8")
    # Same Windows charmap bug as tools/exec/scripts.py's _run_python_script --
    # see that function's comment for the full explanation. Node itself
    # always writes UTF-8 to a piped (non-TTY) stdout/stderr regardless of
    # the console codepage, so only the host-side write_text above (this
    # process writing script.js to disk) needs the explicit encoding here;
    # the subprocess.run encoding below still has to match on the read side.
    env = {
        **child_env(session_env),
        "NODE_PATH": str(node_env_dir / "node_modules"),
    }
    # Only our own TEMP can safely pass to background or turn cleanup.
    env.update(dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(scratch_dir)))
    guard = node_guard_args(node, writable_roots(workspace_root, [*extra_writable, scratch_dir]))
    before = snapshot_workspace(workspace_root)
    keep = detachable.cut_output_dir(state_dir) if detachable else None
    handed_over = False
    try:
        outputs = ScriptOutputs(revisions)
        preload = (
            _office_outputs.preload(script_path, scratch_dir, env) if outputs.watched else []
        )
        ran = run_to_end(
            # Resolved via shutil.which -- same Windows PATHEXT bug
            # runtime_lg/mcp.py's _to_lg_connection already documents;
            # `node` is a real .exe on Windows (not a .cmd like npm/
            # npx), but the same PATH-search gap still applies to
            # locating it via a bare name through CreateProcess.
            [node, *(guard or []), *preload, str(script_path)],
            str(workspace_root),
            env,
            timeout,
            language="node",
            description=description,
            script=script,
            scratch_dir=scratch_dir,
            detachable=detachable,
            isolation=isolation,
        )
        if ran.detached is not None:
            handed_over = True
            return ran.detached
        if ran.timed_out:
            result = timed_out_result(ran, timeout, keep)
            return with_files_written(result, before, workspace_root)
        blocked, stderr = blocked_write(without_guard_warnings(ran.stderr))
        finished: dict[str, object] = {
            "exit_code": ran.returncode,
            "stdout": truncate_script_output(ran.stdout, keep),
            "stderr": truncate_script_output(
                stderr
                + (refusal_note(blocked) if blocked else "")
                + (denied_note(stderr) if isolation is not None else "")
            ),
            "timed_out": False,
        }
        if blocked:
            finished["blocked_write"] = blocked
            folder = suggested_folder(blocked)
            if folder:
                finished["blocked_folder"] = folder
        if guard is None:
            finished["folder_guard"] = "off: this Node is too old (22 or newer needed)"
        result = with_files_written(finished, before, workspace_root)
        if not blocked and ran.returncode == 0:
            outputs.confirm(scratch_dir, workspace_root, extra_writable)
            handed_over = WorkspaceScope.keep_scratch_for_images(
                workspace_root, scratch_dir, Isolation.remove_run_dirs
            )
        return result
    finally:
        if not handed_over:
            Isolation.remove_run_dirs(scratch_dir)


def build_node_script_tools(
    workspace_root: str | Path,
    state_dir: str | Path,
    *,
    extra_writable: Sequence[str | Path] = (),
    extra_readable: Sequence[str | Path] = (),
    session_env: Callable[[], Mapping[str, str]] | None = None,
    detachable: Detachable | None = None,
    revisions: Revisions | None = None,
) -> list[Callable[..., Any]]:
    """Return the tool callables the Coordinator agent can call. `state_dir`
    is required for the same reason RunPython's is -- the node-env
    directory this tool depends on has nowhere else to live."""
    root = Path(workspace_root)
    state = Path(state_dir)
    folders = [Path(p) for p in extra_writable]
    readable = [Path(p) for p in extra_readable]

    def run_node_script(
        script: str, description: str, timeout: float = _DEFAULT_TIMEOUT
    ) -> dict[str, object]:
        """Run a Node.js script and return its output -- reach for this, instead
        of WritePresentation, when a slide needs something WritePresentation's markdown-to-
        fixed-layout model can't express: custom shapes, multi-column layouts,
        precise positioning, icons. On Windows, when this computer passed
        coscribe's isolation check, the script runs isolated: it can read the
        workspace and the folders added to this conversation, and write in the
        workspace and the read-write ones, but cannot delete, rename or move
        files there, nor reach any other folder; use DeleteFile or MoveFile
        for those. It has the network only if the user gave this conversation
        full network access; fetch with the web tools otherwise. If the check
        failed, the run is refused unless the user allowed it; unisolated, only
        writes outside those folders are refused. A refused
        write is named in the result's `blocked_write`. It runs with its working
        directory set to the workspace root, so relative paths land there.

        Runs against a dedicated Node.js environment (not connected to
        this project's own frontend/ build) that already has pptxgenjs
        available via `require("pptxgenjs")` -- write a normal CommonJS
        script the way Anthropic's own pptx Skill does, then call
        `pres.writeFile({ fileName: "..." })` to save the deck under the
        workspace. Any other npm package the script needs (e.g. for
        rendering icons) must be installed in that environment first --
        `require()` a package that isn't there and the script fails with the
        normal Node.js "Cannot find module" error; then ask the user to
        install it with InstallPackage and run the script again.

        `description` is a short, plain-language summary of what the
        script does (e.g. "Build a 3-slide deck comparing Q1-Q3 revenue
        with a two-column layout") -- shown alongside the script text
        wherever this call is presented for approval, so someone who
        doesn't read JavaScript can still tell what's about to run.

        Args:
            script: the complete Node.js (CommonJS) source to run
            description: one sentence, plain language, what this script does
            timeout: seconds to wait for it (capped at 600); still running then, it moves to
                the background and its outcome comes to you when it ends
        """
        return _run_node_script(
            root,
            state,
            script,
            timeout,
            folders,
            session_env() if session_env else None,
            detachable,
            description,
            readable,
            revisions,
        )

    return [
        tool_metadata(run_node_script, name="RunNode", risk_category="EXEC", category="scripts"),
    ]
