"""A guard rail around `RunPython`/`RunNode`: a script may
only write inside the workspace and the folders the conversation added --
the same folders the file tools are held to.

**Not a security boundary.** A script can still launch programs, and
Python code that calls the operating system directly gets past the hook
below. It turns a model's mistake (saving to the wrong place, tidying the
wrong folder) into a refusal that says which folder to add, instead of a
file in a place nobody looks. Reads are left open: libraries, fonts and
the user's own input files live all over the disk.

Python has no permission model of its own, so the guard is an audit hook
installed by a small wrapper (kept here as source, written beside the
script: a frozen build has no .py files to point at). Node has one built
in (`--permission`), used when the installed Node is new enough.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

from ...runtime import Environments

_BLOCKED_MARK = "COSCRIBE_BLOCKED_WRITE:"
# Windows replaces TEMP and TMP in an AppContainer; the wrapper restores them from this one.
SCRATCH_TEMP_VAR = "COSCRIBE_SCRATCH_TEMP"


PYTHON_WRAPPER = r"""
import atexit, json, os, runpy, sys, tempfile

config = json.load(open(sys.argv[1], encoding="utf-8"))
# Windows points an AppContainer process's TEMP and TMP at the container's own folder, which
# this guard refuses; tempfile's probe then falls through to the working directory, the
# workspace, and its probe files stay there because a container can't delete them. Pinned,
# tempfile never probes.
scratch = os.environ.get("@@SCRATCH_VAR@@")
if scratch:
    tempfile.tempdir = os.environ["TEMP"] = os.environ["TMP"] = scratch
# On Windows 3.13+ tempfile asks for an owner-only ACL. That excludes the
# AppContainer itself. In this run's TEMP only, inherit its scratch grant.
if scratch and sys.platform == "win32" and sys.version_info >= (3, 13):
    _scratch = os.path.normcase(os.path.realpath(scratch)) + os.sep
    _mkdir = os.mkdir

    def mkdir(path, mode=0o777, *, dir_fd=None):
        if mode == 0o700 and dir_fd is None:
            real = os.path.normcase(os.path.realpath(os.fsdecode(path)))
            if real.startswith(_scratch):
                mode = 0o777
        return _mkdir(path, mode, dir_fd=dir_fd)

    os.mkdir = mkdir

script = sys.argv[2]
roots = [os.path.normcase(os.path.realpath(p)) for p in config["write"]]
blocked = []
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
NULL_DEVICES = {"nul", os.devnull.lower()}


def check(path):
    if path is None or isinstance(path, int):
        return
    try:
        path = os.fsdecode(path)
    except TypeError:
        return
    if path.lower() in NULL_DEVICES:
        return
    real = os.path.normcase(os.path.realpath(path))
    if any(real == root or real.startswith(root + os.sep) for root in roots):
        return
    blocked.append(path)
    raise PermissionError(
        "coscribe: writing outside the allowed folders is blocked: " + path
    )


def hook(event, args):
    if event == "open":
        if args[2] & WRITE_FLAGS:
            check(args[0])
    elif event in ("os.remove", "os.rmdir", "os.mkdir", "os.truncate"):
        check(args[0])
    elif event == "os.rename":
        check(args[0])
        check(args[1])
    elif event in ("os.symlink", "os.link"):
        check(args[1])


def report():
    # A script often catches the refusal and prints its own message, so this
    # runs however it ended. The interpreter's own files are not the user's.
    own = [os.path.normcase(os.path.realpath(p)) for p in {sys.prefix, sys.base_prefix}]
    for path in blocked:
        real = os.path.normcase(os.path.realpath(path))
        if path.endswith(".pyc") or any(real.startswith(p + os.sep) for p in own):
            continue
        sys.stderr.write("@@MARK@@" + path + "\n")
        return


_makedirs = os.makedirs


def makedirs(name, mode=0o777, exist_ok=False):
    # In the Windows sandbox the folders above an allowed one can't be seen, so the stock
    # makedirs, which looks at each parent first, climbs to the drive and tries to make it.
    if exist_ok and os.path.isdir(name):
        return
    _makedirs(name, mode, exist_ok)


# os.makedirs calls itself for the parents through this module name, so they go through it too.
os.makedirs = makedirs
sys.dont_write_bytecode = True
atexit.register(report)
sys.addaudithook(hook)
if sys.argv[3:] == ["--office-outputs"]:
    runpy.run_path(os.path.join(os.path.dirname(__file__), "output.py"))
sys.argv = [script]
runpy.run_path(script, run_name="__main__")
""".replace("@@MARK@@", _BLOCKED_MARK).replace("@@SCRATCH_VAR@@", SCRATCH_TEMP_VAR)


def writable_roots(workspace_root: Path, extra_writable: list[Path]) -> list[str]:
    """Where a script may write: the workspace, the added folders, and the
    temp folder (libraries and the script's own scratch files use it)."""
    folders = [workspace_root, *extra_writable, Path(tempfile.gettempdir())]
    return list(dict.fromkeys(str(p.expanduser().resolve()) for p in folders))


def write_python_wrapper(scratch_dir: Path, roots: list[str]) -> tuple[Path, Path]:
    """(wrapper path, config path) inside `scratch_dir`."""
    config = scratch_dir / "guard.json"
    config.write_text(json.dumps({"write": roots}), encoding="utf-8")
    wrapper = scratch_dir / "guard_runner.py"
    wrapper.write_text(PYTHON_WRAPPER, encoding="utf-8")
    return wrapper, config


_NODE_FLAG_SETS = (
    # Newest spelling first; older Nodes call the switch experimental and
    # know fewer of the allowances.
    ("--permission", "--allow-addons"),
    ("--permission",),
    # Node 20 prints an ExperimentalWarning and two SecurityWarnings on every
    # run under these flags, which would land in every script's stderr.
    # --disable-warning arrived in 20.11; earlier Nodes reject it and fall
    # through to the next set.
    (
        "--experimental-permission",
        "--disable-warning=ExperimentalWarning",
        "--disable-warning=SecurityWarning",
    ),
    ("--experimental-permission",),
)
_NODE_ALLOWANCES = ("--allow-fs-read=*", "--allow-child-process", "--allow-worker")
_node_guard_flags: dict[str, tuple[str, ...] | None] = {}


def _probe_node_flags(node: str) -> tuple[str, ...] | None:
    for switches in _NODE_FLAG_SETS:
        flags = (*switches, *_NODE_ALLOWANCES)
        try:
            probe = subprocess.run(
                [node, *flags, "-e", ""], capture_output=True, timeout=20, check=False
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if probe.returncode == 0:
            return flags
    return None


def node_guard_args(node: str, roots: list[str]) -> list[str] | None:
    """Node's own flags limiting writes to `roots`, or None when this Node
    has no permission model (the script then runs unguarded)."""
    if node not in _node_guard_flags:
        _node_guard_flags[node] = _probe_node_flags(node)
    flags = _node_guard_flags[node]
    if flags is None:
        return None
    return [*flags, *(f"--allow-fs-write={root}" for root in roots)]


_NODE_DENIED = re.compile(
    r"permission: 'FileSystemWrite',\s*resource: '((?:[^'\\]|\\.)*)'", re.DOTALL
)


def blocked_write(stderr: str) -> tuple[str | None, str]:
    """(the path a script was stopped from writing, `stderr` without the
    guard's own marker line)."""
    path: str | None = None
    kept: list[str] = []
    for line in stderr.splitlines(keepends=True):
        if line.startswith(_BLOCKED_MARK):
            path = path or line[len(_BLOCKED_MARK) :].strip()
        else:
            kept.append(line)
    clean = "".join(kept)
    if path is None:
        found = _NODE_DENIED.search(clean)
        if found:
            path = found.group(1).replace("\\\\", "\\")
    return path, clean


_NODE_GUARD_WARNING = re.compile(
    r"^\(node:\d+\) (?:"
    r"(?:\[PERM(?:0001|0002|0006)\] )?SecurityWarning: The flag --allow-.*"
    r"|ExperimentalWarning: Permission is an experimental feature.*)\r?\n"
    r"(?:\(Use `(?i:node(?:\.exe)?) --trace-warnings \.\.\.` "
    r"to show where the warning was created\)\r?\n)?",
    re.MULTILINE,
)


def without_guard_warnings(stderr: str) -> str:
    """Remove permission-switch startup warnings and their adjacent trace hint.

    Node's hint uses the executable basename (node.EXE on some Windows
    installations). Other warnings and their trace hints describe the script
    and must remain in stderr.
    """
    return _NODE_GUARD_WARNING.sub("", stderr)


def suggested_folder(blocked: str) -> str | None:
    """The folder to offer adding for a refused write: the nearest one that
    exists, unless that is too broad (`Environments.too_broad`)."""
    path = Path(blocked)
    for candidate in (path, *path.parents):
        if candidate.is_dir():
            return None if Environments.too_broad(candidate) else str(candidate)
    return None


def refusal_note(path: str) -> str:
    return (
        f'\n[coscribe] The script was stopped from writing "{path}": it is outside the '
        "workspace and the folders added to this conversation. Write inside the workspace "
        "instead, or ask the user to add that folder (the chat shows an Add folder button)."
    )


_LOCKED_FILE_ERROR = re.compile(
    r"PermissionError: \[(?:Errno 13|WinError (?:5|32|33))\][^\n]*?['\"]([^'\"\n]+)['\"]"
)


def locked_file_note(stderr: str) -> str:
    """A script that couldn't write a file because Excel/Word has it open
    ends in a PermissionError; say what that usually means so the model
    asks the user instead of chmod-ing or saving somewhere else."""
    match = _LOCKED_FILE_ERROR.search(stderr)
    if match is None:
        return ""
    name = Path(match.group(1)).name
    return (
        f'\n[coscribe] "{name}" could not be written: it is probably open in another '
        "program (Excel, Word, a PDF viewer) or read-only. End your turn here: tell the user "
        f"in plain words to close {name} and to tell you when to continue. Don't retry it, "
        "wait on a timer, name a program's process, change the file's attributes or touch its "
        "~$ lock file, and don't save a copy under another name unless they say so."
    )
