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
from ._edit_scope import Target
from ._script_edit import run_edit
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
        preload = _office_outputs.preload(script_path, scratch_dir, env) if outputs.watched else []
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
            return ran.report(with_files_written(result, before, workspace_root))
        blocked, stderr = blocked_write(ran.stderr)
        hint = ran.document_hint(stderr)
        finished: dict[str, object] = {
            "exit_code": ran.returncode,
            "stdout": truncate_script_output(ran.stdout, keep),
            "stderr": truncate_script_output(
                stderr
                + (refusal_note(blocked) if blocked else "")
                + ("" if hint else locked_file_note(stderr))
                + (denied_note(stderr) if isolation is not None and not hint else "")
            )
            + hint,
            "timed_out": False,
        }
        if blocked:
            finished["blocked_write"] = blocked
            folder = suggested_folder(blocked)
            if folder:
                finished["blocked_folder"] = folder
        result = ran.report(with_files_written(finished, before, workspace_root))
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
        script: str,
        description: str,
        timeout: float = _DEFAULT_TIMEOUT,
        path: str | None = None,
        scope: list[Target] | None = None,
    ) -> dict[str, object]:
        """Run a Python script and return its output. For a verified Office edit, specify
        both path and scope. The script must save the private copy at the same relative
        path. A verified receipt covers modeled fields and the expected values only.

        Without a target you can create files in the workspace (cwd) and writable folders.
        Windows isolation makes existing workspace XLSX, DOCX, PPTX and PDF files read-only.
        Specify path and scope for Office edits or use EditPdf. Use DeleteFile or MoveFile
        for deletes and moves. Network needs full access. After a failed isolation test
        the user must allow an exception. Outside isolation, changes are unverified and
        the folder guard only catches mistakes.

        Use Python to execute code for data analysis beyond the built-in tools, such
        as processing thousands of rows. Its dedicated environment includes
        openpyxl, python-docx, python-pptx, pandas, pdfplumber, pypdf and reportlab.
        On ModuleNotFoundError, ask the user to install the package with InstallPackage.
        The approval shows your description alongside the script.

        Args:
            script: the complete Python source to run
            description: one sentence, plain language, what this script does
            timeout: seconds to wait for it (capped at 600); still running then, it moves to
                the background and its outcome comes to you when it ends, except scoped edits
            path: for a verified edit, one existing workspace-relative XLSX, PPTX or DOCX.
                With scope, runs offline in Windows isolation on a private copy at this relative
                path. No background handoff. Only this file can be published, after verification.
            scope: required with path. List each original Excel cell (sheet, cell, field value),
                PowerPoint shape (slide_id, shape_id, field text) or Word paragraph (paragraph_id
                or unique exact anchor, field text) with its expected new value. All must change.
        """
        if path is not None or scope is not None:

            def command(source: Path, scratch: Path) -> tuple[list[str], dict[str, str]]:
                wrapper, config = write_python_wrapper(source.parent, [str(scratch)])
                python = venv_python(state.resolve() / "script-env")
                return [str(python), str(wrapper), str(config), str(source)], {
                    **child_env(session_env() if session_env else None),
                    "PYTHONIOENCODING": "utf-8",
                    "PYTHONUTF8": "1",
                    "PYTHONDONTWRITEBYTECODE": "1",
                    "MPLCONFIGDIR": str(scratch),
                }

            return run_edit(
                root,
                state,
                name=path,
                scope=scope,
                action="RunPython",
                script=script,
                description=description,
                timeout=min(max(timeout, 1.0), _MAX_TIMEOUT),
                detachable=detachable,
                revisions=revisions,
                command=command,
            )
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
