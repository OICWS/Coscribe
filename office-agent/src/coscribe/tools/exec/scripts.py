"""``RunPython`` -- one of two tools in this package classified
``risk_category="EXEC"`` (see ``tools/exec/node_scripts.py`` for the other).

**Isolation where the machine allows it** (decision 0021). On Windows, when
the self-test passed, the script runs in an AppContainer (`isolation.py`)
that reaches only the conversation's folders: read-only ones `RX`, read-write
ones without delete or rename, and a child process inherits that. Elsewhere,
or when the self-test failed, the approval prompt showing the full script
text is the safety mechanism, and `script_guard.py` refuses writes outside
the folders: a guard rail against a model's mistakes, not a boundary, since
code calling the operating system directly gets past it.

Deliberately no import/library allowlist either, for the same reason
Claude Code's own Bash tool doesn't restrict what commands can run: any such
restriction is trivially bypassable (``__import__``, ``importlib``,
``subprocess.run(["pip", "install", ...])``) and would only offer a false
sense of security while blocking legitimate use. The one thing this *does*
control -- deliberately, and for a different reason -- is which Python
environment the script runs in: ``tools/exec/script_env.py``'s dedicated venv,
kept separate from coscribe's own runtime dependencies so a script
installing a package can't destabilize the agent itself. See that module's
docstring.
"""

from __future__ import annotations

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
from .isolation import (
    Isolation,
    denied_note,
    for_scripts,
    new_scratch_dir,
    quiet_stderr,
)
from .running import Detachable, run_to_end, timed_out_result
from .script_env import ensure_script_env, venv_python
from .script_guard import (
    blocked_write,
    locked_file_note,
    refusal_note,
    suggested_folder,
    writable_roots,
    write_python_wrapper,
)

# Matches Claude Code's own Bash tool exactly -- a default long enough for
# real data-processing work, capped short enough that an approved-but-
# runaway script can't hang a session indefinitely. Not guessed: this is
# the live, already-battle-tested balance that tool's own description
# documents (120s default, 600s/10min hard cap).
_DEFAULT_TIMEOUT = 120.0
_MAX_TIMEOUT = 600.0


def _run_python_script(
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
    python = venv_python(ensure_script_env(state_dir))
    extra_writable = WorkspaceScope.allowed_extra_folders(extra_writable)
    extra_readable = WorkspaceScope.allowed_extra_folders(extra_readable)
    isolation = for_scripts(
        state_dir,
        writable=[workspace_root, *extra_writable],
        readable=extra_readable,
        thread_id=detachable.thread_id if detachable else None,
    )

    scratch_dir = new_scratch_dir(state_dir, "coscribe_script_")
    script_path = Isolation.script_inputs(scratch_dir) / "script.py"
    script_path.write_text(script, encoding="utf-8")
    # Windows may default to cp1252 or cp936. Both the script and the child's
    # stdio need UTF-8 for non-Latin text, including comments and tracebacks.
    # Bytecode and font caches would be writes outside the allowed folders.
    env = {
        # The user's variables for this conversation come before what the
        # script runner itself needs, which they must not be able to undo.
        **child_env(session_env),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "MPLCONFIGDIR": str(scratch_dir),
    }
    # Only our own TEMP can safely pass to background or turn cleanup.
    env.update(dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(scratch_dir)))
    wrapper, guard_config = write_python_wrapper(
        script_path.parent, writable_roots(workspace_root, [*extra_writable, scratch_dir])
    )
    before = snapshot_workspace(workspace_root)
    keep = detachable.cut_output_dir(state_dir) if detachable else None
    handed_over = False
    try:
        outputs = ScriptOutputs(revisions)
        preload = (
            _office_outputs.preload(script_path, scratch_dir, env) if outputs.watched else []
        )
        ran = run_to_end(
            [str(python), str(wrapper), str(guard_config), str(script_path), *preload],
            str(workspace_root),
            env,
            timeout,
            language="python",
            description=description,
            script=script,
            scratch_dir=scratch_dir,
            detachable=detachable,
            isolation=isolation,
        )
        if ran.detached is not None:
            handed_over = True
            return ran.detached
        if isolation is not None:
            ran.stderr = quiet_stderr(ran.stderr)
        if ran.timed_out:
            result = timed_out_result(ran, timeout, keep)
            return with_files_written(result, before, workspace_root)
        blocked, stderr = blocked_write(ran.stderr)
        finished: dict[str, object] = {
            "exit_code": ran.returncode,
            "stdout": truncate_script_output(ran.stdout, keep),
            "stderr": truncate_script_output(
                stderr
                + (refusal_note(blocked) if blocked else "")
                + locked_file_note(stderr)
                + (denied_note(stderr) if isolation is not None else "")
            ),
            "timed_out": False,
        }
        if blocked:
            finished["blocked_write"] = blocked
            folder = suggested_folder(blocked)
            if folder:
                finished["blocked_folder"] = folder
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


def build_script_tools(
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
    is required (not optional like other tools' preview support) -- the
    script-env venv this tool depends on has nowhere else to live."""
    root = Path(workspace_root)
    state = Path(state_dir)
    folders = [Path(p) for p in extra_writable]
    readable = [Path(p) for p in extra_readable]

    def run_python_script(
        script: str, description: str, timeout: float = _DEFAULT_TIMEOUT
    ) -> dict[str, object]:
        """Run a Python script and return its output. The ONLY tool that
        executes arbitrary code. On Windows, when this computer passed
        coscribe's isolation check, the script runs isolated: it can read the
        workspace and the folders added to this conversation, and write in the
        workspace and the read-write ones, but cannot delete, rename or move
        files there, nor reach any other folder; use DeleteFile or MoveFile
        for those. It has the network only if the user gave this conversation
        full network access; fetch with the web tools otherwise. If the check
        failed, the run is refused unless the user allowed it; unisolated, only
        writes outside those folders are refused. A refused
        write is named in the result's `blocked_write` -- then write inside the
        workspace, or ask the user to add that folder. It runs with its working
        directory set to the workspace root, so relative paths land there.

        Runs against a dedicated Python environment (not the one
        coscribe itself runs on) that already has openpyxl, python-docx,
        python-pptx, pandas, pdfplumber, pypdf and reportlab available -- the same libraries
        this package's own document/spreadsheet/presentation tools use, so
        a script can read/write .xlsx/.docx/.pptx files the same way they
        do, just with arbitrary Python logic (loops, pandas, multi-step
        calculations) instead of one fixed tool call. Reach for this when a
        task doesn't fit the built-in document/spreadsheet/presentation
        tools' shape -- e.g. processing thousands of rows, or a multi-step
        transformation those tools can't express in one call. Any other
        package the script needs must be installed in that environment
        first -- `import` a package that isn't there and the script fails
        with the normal Python ModuleNotFoundError; then ask the user to
        install it with InstallPackage and run the script again.

        `description` is a short, plain-language summary of what the
        script does (e.g. "Sum the Revenue column in sales.xlsx and print
        the total") -- shown alongside the script text wherever this call
        is presented for approval, so someone who doesn't read Python can
        still tell what's about to run.

        Args:
            script: the complete Python source to run
            description: one sentence, plain language, what this script does
            timeout: seconds to wait for it (capped at 600); still running then, it moves to
                the background and its outcome comes to you when it ends
        """
        return _run_python_script(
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
        tool_metadata(
            run_python_script, name="RunPython", risk_category="EXEC", category="scripts"
        ),
    ]
