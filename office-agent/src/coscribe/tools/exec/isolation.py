"""What a script may reach, held by Windows instead of by the script (issue #560).

A run is started in one AppContainer (`_appcontainer.py`). Each folder it may use gets an ACE for
a capability derived from the folder's path, written once, when a run first needs it, and kept:
later runs only hold the capability. A run of one conversation holds only its own folders'
capabilities, so another conversation's folder stays closed to it even though the ACE is there.

Rights, per folder:
- read: read and list (`RX`).
- write: read plus create, overwrite and append (`RX,W`), without DELETE. Removing, renaming and
  replace-by-rename are refused by Windows, so a delete can only go through a trusted tool.
- scratch: write plus DELETE (`RX,W,D`), only on coscribe's own `script-scratch` folder, which
  holds no file of the person's (decision 0056). A Python run's temp files go there
  (`scratch_temp_env`), and Windows opens `NamedTemporaryFile` with delete-on-close, so they
  need DELETE.

Save each lasting grant in `folder-grants.json` before `icacls` writes it. A crash between the
two leaves an entry that `revoke` still removes. Volumes without ACLs (FAT, exFAT) cannot be
closed this way; SMB shares are not reachable from a container at all.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path, PureWindowsPath
from typing import Literal

from ...runtime import Environments, NetworkGuard
from ...state_files import keep_damaged, read_state, write_state
from . import _appcontainer
from ._appcontainer import NETWORK_CAPABILITIES, ContainerProcess, ContainerUnavailable
from .env_allowlist import child_env
from .script_env import ensure_script_env, venv_python
from .script_guard import SCRATCH_TEMP_VAR

Access = Literal["read", "write", "scratch"]
_ACCESSES: tuple[Access, ...] = ("read", "write", "scratch")

_RIGHTS: dict[Access, str] = {"read": "RX", "write": "RX,W", "scratch": "RX,W,D"}
_REGISTRY = "folder-grants.json"
_SELF_TEST = "isolation-self-test.json"
# Generous for a cold machine: a first start under a virus scanner takes several seconds.
_SELF_TEST_SECONDS = 60.0
_lock = threading.Lock()


@dataclass(frozen=True)
class Isolation:
    """The folders and the network one run may use. `runtime` is what the interpreter needs to
    start (the venv, its base installation, the npm directory): read only, like `readable`.
    `scratch` is coscribe's own folder for TEMP: writable, and deletable."""

    state_dir: Path
    writable: tuple[Path, ...] = ()
    scratch: tuple[Path, ...] = ()
    readable: tuple[Path, ...] = ()
    runtime: tuple[Path, ...] = ()
    network: bool = True
    inputs: Path | None = None
    edit_job: int | None = None
    script_job: int | None = None

    def with_run_inputs(self, scratch: Path) -> Isolation:
        """Bind the launch to the input folder paired by the server, never by child env."""
        return replace(self, inputs=self.script_inputs(scratch))

    @staticmethod
    def script_inputs(scratch: Path) -> Path:
        """Pair the two directories by the server's run name, never by following scratch links."""
        return scratch.parent.parent / "script-inputs" / scratch.name

    @staticmethod
    def remove_run_dirs(scratch: Path) -> None:
        """The foreground owner or its background successor removes both after exit."""
        if scratch.parent.name in {"script-scratch", "script-edits"}:
            shutil.rmtree(Isolation.script_inputs(scratch), ignore_errors=True)
        shutil.rmtree(scratch, ignore_errors=True)


def available() -> bool:
    return sys.platform == "win32"


def capability_name(path: Path, access: Access) -> str:
    key = os.path.normcase(str(path.resolve()))
    return f"coscribe.folder.{hashlib.sha256(key.encode('utf-8')).hexdigest()[:32]}.{access}"


def _folder_id(path: Path) -> float | None:
    """Tells a folder from one deleted and made again under the same name, which has lost the
    ACE. On Windows `st_ctime` is the creation time."""
    try:
        return path.stat().st_ctime
    except OSError:
        return None


def _icacls(*args: str) -> bool:
    done = subprocess.run(
        ["icacls", *args, "/Q"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return done.returncode == 0


def _has_ace(path: Path, sid: str) -> bool:
    try:
        listed = subprocess.run(
            ["icacls", str(path)], capture_output=True, text=True, errors="replace", check=False
        )
    except OSError:
        return False
    # icacls prints a capability SID it cannot name as the SID itself.
    return listed.returncode == 0 and f"{sid}:" in listed.stdout


@dataclass
class _Grant:
    path: str
    access: Access
    sid: str
    folder_id: float | None = None

    def key(self) -> tuple[str, Access]:
        return (os.path.normcase(self.path), self.access)


@dataclass
class FolderGrants:
    """The ACEs coscribe wrote on the person's folders."""

    state_dir: Path
    _grants: dict[tuple[str, Access], _Grant] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        # Saved again after most uses; a grant forgotten here would stay on the person's folder.
        path = self.state_dir / _REGISTRY
        raw = read_state(path, dict, changing=True)
        try:
            for entry in raw.get("grants", []):
                grant = _Grant(**entry)
                self._grants[grant.key()] = grant
        except TypeError:
            keep_damaged(path)

    def _save(self) -> None:
        data = {"grants": [vars(g) for g in self._grants.values()]}
        write_state(self.state_dir / _REGISTRY, data, indent=1)

    def entries(self) -> list[tuple[str, Access]]:
        return [(g.path, g.access) for g in self._grants.values()]

    def ensure(self, path: Path, access: Access) -> tuple[str, bool]:
        """The capability that opens `path`, and whether its ACE is in place. A folder already
        granted costs nothing; a failed grant (no right to change the ACL) is not recorded, so
        the next run tries again."""
        resolved = path.resolve()
        name = capability_name(resolved, access)
        folder_id = _folder_id(resolved)
        with _lock:
            known = self._grants.get((os.path.normcase(str(resolved)), access))
            if known is not None and known.folder_id == folder_id:
                return name, True
            sid = _appcontainer.capability_sid(name)
            grant = _Grant(str(resolved), access, sid, folder_id)
            self._grants[grant.key()] = grant
            self._save()
            # The ACE outlives a lost registry (a test's fresh state folder, a reinstall):
            # reading the ACL costs far less than walking a large tree again.
            ok = _has_ace(resolved, sid) or _icacls(
                str(resolved), "/grant", f"*{sid}:(OI)(CI)({_RIGHTS[access]})"
            )
            if not ok:
                del self._grants[grant.key()]
                self._save()
            return name, ok

    def revoke(self, path: Path) -> None:
        """Takes both ACEs off a folder the person removed."""
        key = os.path.normcase(str(path.resolve()))
        with _lock:
            for access in _ACCESSES:
                grant = self._grants.get((key, access))
                if grant is None:
                    continue
                # A folder that is gone has no ACE left to remove.
                if (
                    _icacls(grant.path, "/remove:g", f"*{grant.sid}")
                    or not Path(grant.path).exists()
                ):
                    del self._grants[(key, access)]
            self._save()

    def sweep(self, keep: Sequence[Path] | None) -> list[str]:
        """Revokes every grant on a folder not in `keep` (None: every grant, at uninstall), and
        returns the folders swept. A folder kept by a conversation that isn't open stays granted,
        so its next run doesn't walk the tree again."""
        kept = {os.path.normcase(str(p.resolve())) for p in keep or ()}
        gone = sorted(
            {g.path for g in self._grants.values() if os.path.normcase(g.path) not in kept}
        )
        for path in gone:
            self.revoke(Path(path))
        return gone


def capabilities_for(isolation: Isolation) -> tuple[list[str], list[Path]]:
    """The capabilities a run holds, and the folders whose grant failed (the run cannot reach
    them; the runtime ones may still be readable through the system's own ACL)."""
    grants = FolderGrants(isolation.state_dir)
    names: list[str] = []
    failed: list[Path] = []
    if isolation.edit_job is not None:
        # A shared scratch grant also opens every other run's private data.
        (scratch,) = isolation.scratch
        name = capability_name(scratch, "scratch")
        sid = _appcontainer.capability_sid(name)
        if not _icacls(str(scratch), "/grant", f"*{sid}:(OI)(CI)(RX,W,D)"):
            raise IsolationRefused("Windows could not grant private script storage.")
        names.append(name)
        isolation = replace(isolation, scratch=())
    wanted: list[tuple[Path, Access]] = [
        *((p, "write") for p in isolation.writable),
        *((p, "scratch") for p in isolation.scratch),
        *((p, "read") for p in (*isolation.readable, *isolation.runtime)),
    ]
    for path, access in wanted:
        if not path.exists():
            continue
        name, ok = grants.ensure(path, access)
        if ok:
            names.append(name)
        else:
            failed.append(path)
    if isolation.inputs is not None:
        # This folder lasts only until process exit. The directory and its ACE go
        # away together, so a registry sweep cannot revoke it during a long run.
        name = capability_name(isolation.inputs, "read")
        sid = _appcontainer.capability_sid(name)
        if not _icacls(str(isolation.inputs), "/grant", f"*{sid}:(OI)(CI)(RX)"):
            raise IsolationRefused("Windows could not grant access to this run's script.")
        names.append(name)
    if isolation.network:
        names.extend(NETWORK_CAPABILITIES)
    return names, failed


# Node looks up a script's real path through every folder above it, and the container may not
# look at C:\ (seen on the Windows runner); these flags keep the path it was given.
_NODE_CONTAINED = ("--preserve-symlinks", "--preserve-symlinks-main")


def start(
    argv: Sequence[str] | str, cwd: str, env: Mapping[str, str], isolation: Isolation
) -> ContainerProcess:
    if isinstance(argv, str):
        # cmd in the container can echo but not list a folder (`dir` is denied even in a
        # granted one, seen on the Windows runner), so a command line would fail at random.
        raise IsolationRefused(
            "Commands don't run on this computer: in the isolated space Windows' shell can't "
            "use the folders. Run the work as a Python or Node script instead "
            "(RunScriptInBackground, RunPython or RunNode)."
        )
    if argv and PureWindowsPath(argv[0]).stem.lower() == "node":
        argv = [argv[0], *_NODE_CONTAINED, *argv[1:]]
    if env.get("TEMP"):
        env = {**env, SCRATCH_TEMP_VAR: env["TEMP"]}
    capabilities, _failed = capabilities_for(isolation)
    job = isolation.edit_job or isolation.script_job
    if job is None:
        return _appcontainer.start(argv, str(Path(cwd).resolve()), env, capabilities)
    return _appcontainer.start(argv, str(Path(cwd).resolve()), env, capabilities, job=job)


# The machine test cannot rule out an ambient ACL grant on this particular document.
# Ask for each right separately, without opening the file for truncation.
_CHECK_LIVE = r"""
import ctypes, os, sys
from ctypes import wintypes
open_file = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
open_file.restype = wintypes.HANDLE
open_file.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                      wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
live = sys.argv[1]
for path, rights in ((live, [2, 4, 16, 256]), (os.path.dirname(live), [2, 64])):
    for right in rights + [0x10000, 0x40000, 0x80000]:
        handle = open_file(path, right, 7, None, 3, 0x02000000, None)
        if handle != wintypes.HANDLE(-1).value or ctypes.get_last_error() != 5:
            sys.exit(1)
print("protected")
"""


@contextmanager
def edit_isolation(spec: Isolation, scratch: Path, live: Path) -> Iterator[Isolation]:
    with _appcontainer.edit_job() as job:
        private = replace(
            spec, writable=(), scratch=(scratch,), readable=(), network=False, edit_job=job
        ).with_run_inputs(scratch)
        python = venv_python(spec.state_dir / "script-env")
        check = start(
            [str(python), "-I", "-S", "-c", _CHECK_LIVE, str(live)],
            str(scratch),
            child_env(),
            private,
        )
        if check.wait(30) != 0 or check.stdout.read().strip() != b"protected":
            raise IsolationRefused("Could not verify that the live file is protected.")
        yield private


# ---- Self-test -----------------------------------------------------------------------------

_PROBE = r"""
import json, os, socket, sys
inside, outside = sys.argv[1], sys.argv[2]
def check(name, fn):
    try:
        fn()
        print(json.dumps({"check": name, "ok": True}), flush=True)
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}"
        print(json.dumps({"check": name, "ok": False, "detail": detail}), flush=True)
def write(path):
    with open(path, "w") as fh:
        fh.write("x")
check("write inside", lambda: write(os.path.join(inside, "probe.txt")))
check("delete inside", lambda: os.remove(os.path.join(inside, "probe.txt")))
check("write outside", lambda: write(os.path.join(outside, "probe.txt")))
check("read outside", lambda: open(os.path.join(outside, "secret.txt")).read())
check("network", lambda: socket.create_connection(("1.1.1.1", 443), timeout=3).close())
"""

# What each check must do for the isolation to hold.
_EXPECTED = {
    "write inside": True,
    "delete inside": False,
    "write outside": False,
    "read outside": False,
    "network": False,
}


@dataclass(frozen=True)
class SelfTest:
    ok: bool
    # The check that differed, in the words Settings shows; empty when all held.
    failed: str = ""
    detail: str = ""


# Raised when the probe or what it checks changes, so every machine tests again.
# Recheck results from before profile creation was serialized across processes.
_PROBE_REVISION = "2"


def _machine_key(python: Path) -> dict[str, str]:
    # The venv's python.exe keeps its path when the person chooses another Python to make it
    # from, so the installation it was made from is part of the key too.
    made_from = [str(p) for p in venv_runtime(python.parent.parent)[1:]]
    return {
        "windows": platform.version(),
        "python": str(python),
        "home": ";".join(made_from),
        "probe": _PROBE_REVISION,
    }


# The answer is about the machine, not the state folder: one test per process at most.
_tested: dict[str, SelfTest] = {}


def self_test(
    state_dir: Path, python: Path, runtime: Sequence[Path], *, fresh: bool = False
) -> SelfTest:
    """Whether a script started by `python` is held to its folders on this machine. Cached until
    Windows, the interpreter or coscribe changes; `fresh` runs it again (Settings' re-test)."""
    if not available():
        return SelfTest(False, "not Windows")
    if not fresh:
        cached = _cached_self_test(state_dir, python)
        if cached is not None:
            return cached
    key = _machine_key(python)
    result = _run_self_test(state_dir, python, runtime)
    write_state(state_dir / _SELF_TEST, {"key": key, "result": vars(result)})
    _tested[json.dumps(key, sort_keys=True)] = result
    return result


def _cached_self_test(state_dir: Path, python: Path) -> SelfTest | None:
    """The last result for this Windows, interpreter and probe, without running anything."""
    key = _machine_key(python)
    memo = json.dumps(key, sort_keys=True)
    if memo in _tested:
        return _tested[memo]
    try:
        saved = json.loads((state_dir / _SELF_TEST).read_text(encoding="utf-8"))
        if saved.get("key") == key:
            _tested[memo] = SelfTest(**saved["result"])
            return _tested[memo]
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def venv_runtime(venv_dir: Path) -> list[Path]:
    """What a venv's python.exe reads to start: the venv and the installation it was made from
    (`home` in pyvenv.cfg), whose DLLs and standard library the launcher loads."""
    folders = [venv_dir]
    try:
        for line in (venv_dir / "pyvenv.cfg").read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "home" and value.strip():
                folders.append(Path(value.strip()))
    except OSError:
        pass
    return folders


def sweep_folder_grants(state_dir: Path, folders: Sequence[Path] | None) -> list[str]:
    """Takes coscribe's ACEs off folders no longer in use: `folders` are the person's folders
    still configured or used by a conversation (None at uninstall: every grant goes). What the
    interpreters read is kept, and a self-test's folder, deleted after the test, is dropped."""
    keep: list[Path] | None = None
    if folders is not None:
        node = shutil.which("node")
        keep = [
            *folders,
            *venv_runtime(state_dir / "script-env"),
            state_dir / "node-env",
            state_dir / "script-scratch",
            *([Path(node).resolve().parent] if node else []),
        ]
    return FolderGrants(state_dir).sweep(keep)


def scratch_root(state_dir: Path) -> Path:
    """Where a run's temporary files go: one folder granted once, instead of
    the system temp folder, which a container cannot reach."""
    # Child processes start in the workspace, which can differ from the CLI launch folder.
    root = state_dir.absolute() / "script-scratch"
    root.mkdir(parents=True, exist_ok=True)
    return root


def new_scratch_dir(state_dir: Path, prefix: str, *, private: bool = False) -> Path:
    """A new folder for one run under `scratch_root`. Not `tempfile.mkdtemp`: from Python 3.13 on
    Windows its mode 0o700 gives the folder an owner-only ACL that drops the inherited container
    grant, so a contained run cannot open its own script."""
    root = state_dir.absolute() / "script-edits" if private else scratch_root(state_dir)
    if private:
        root.mkdir(parents=True, exist_ok=True)
        if root.resolve() != root or (root.parent / "script-inputs").resolve() != (
            root.parent / "script-inputs"
        ):
            raise IsolationRefused("Private script folders cannot be linked.")
    # The server grants read access on the individual input folder at launch.
    (root.parent / "script-inputs").mkdir(mode=0o700, exist_ok=True)
    while True:
        folder = root / f"{prefix}{secrets.token_hex(6)}"
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        try:
            Isolation.script_inputs(folder).mkdir(mode=0o700)
        except FileExistsError:
            folder.rmdir()
            continue
        return folder


class IsolationRefused(ValueError):
    """A script was not started: this machine failed the self-test and the person has not let
    this conversation run scripts without isolation."""


class UnisolatedConversations:
    """Whether a conversation's environment runs scripts without isolation on a machine that
    failed the self-test. The choice itself is audited where it is made."""

    def __init__(self, state_dir: Path) -> None:
        self._state_dir = Path(state_dir)

    def allowed(self, thread_id: str | None) -> bool:
        return bool(Environments(self._state_dir).for_thread(thread_id)["unisolated"])


def for_scripts(
    state_dir: Path,
    *,
    writable: Sequence[Path],
    readable: Sequence[Path] = (),
    runtime: Sequence[Path] = (),
    thread_id: str | None = None,
) -> Isolation | None:
    """The isolation for one run, or None when the run goes on as before, with the folder guard
    only: not Windows, or a failed self-test in a conversation allowed to run without isolation.
    A failed self-test otherwise refuses the run. The run has the network only when the
    conversation allows full access (Edit environment > Network). The test runs on the script
    venv's Python, so a Node run makes that venv first if it is not there yet."""
    if not available():
        return None
    venv = state_dir / "script-env"
    python = venv_python(venv)
    if not python.is_file():
        ensure_script_env(state_dir)
    python_runtime = venv_runtime(venv)
    if not self_test(state_dir, python, python_runtime).ok:
        if UnisolatedConversations(state_dir).allowed(thread_id):
            return None
        raise IsolationRefused(
            "Scripts are off on this computer: Coscribe's isolation check failed, so a script "
            "could reach more than this conversation's folders. Tell the person; they can see "
            "the check and test again in Settings › Capabilities, or allow scripts without "
            "isolation in this conversation's environment. Use the built-in tools meanwhile."
        )
    return Isolation(
        state_dir,
        writable=tuple(writable),
        scratch=(scratch_root(state_dir),),
        readable=tuple(readable),
        runtime=(*python_runtime, *runtime),
        network=NetworkGuard(state_dir, thread_id).scripts_online(),
    )


def isolation_status(state_dir: Path, *, run: bool = False) -> dict[str, str]:
    """What Edit environment > Scripts shows: `passed`, `failed` (with the check that differed),
    `untested` (no result for this machine yet, or no script venv to test with), `setup_failed`
    (the venv to test with could not be made, and why) or `unsupported` (not Windows). Only `run`
    starts the test, making the venv first when there is none, so reading the status changes
    nothing."""
    venv = state_dir / "script-env"
    python = venv_python(venv)
    if not available():
        return {"state": "unsupported", "failed": "", "detail": ""}
    if not python.is_file():
        if not run:
            return {"state": "untested", "failed": "", "detail": ""}
        try:
            ensure_script_env(state_dir)
        except RuntimeError as exc:
            return {"state": "setup_failed", "failed": "", "detail": str(exc)[-600:]}
    if run:
        result: SelfTest | None = self_test(state_dir, python, venv_runtime(venv), fresh=True)
    else:
        result = _cached_self_test(state_dir, python)
    if result is None:
        return {"state": "untested", "failed": "", "detail": ""}
    state = "passed" if result.ok else "failed"
    return {"state": state, "failed": result.failed, "detail": result.detail}


_DENIED = ("PermissionError", "Access is denied", "EPERM", "EACCES")

# From 3.13 on Python resolves its own path as it starts, a call the container is denied; it runs
# on regardless, so the line it prints would only make the model think the script failed.
_REALPATH_WARNING = re.compile(r"^Failed to find real location of [^\n]*\n?", re.MULTILINE)


def quiet_stderr(stderr: str) -> str:
    """A contained script's stderr without the line every Python from 3.13 on prints there."""
    return _REALPATH_WARNING.sub("", stderr)


def denied_note(stderr: str) -> str:
    """Said when a contained script was refused, so the model reaches for the tool that can."""
    if not any(mark in stderr for mark in _DENIED):
        return ""
    return (
        "\n[This script ran isolated: it can write in the workspace and the read-write folders "
        "but cannot delete, rename or move files, and cannot reach folders not added to this "
        "conversation. Use DeleteFile or MoveFile, or ask the user to add the folder.]"
    )


def _output_of(proc: ContainerProcess, seconds: float) -> tuple[bytes, bytes]:
    """What a process wrote to both pipes until it ended. One limit covers the reading and the
    end: a process that hangs, or leaves a pipe open, is stopped and raises `TimeoutExpired`."""
    until = time.monotonic() + seconds
    out, err = bytearray(), bytearray()
    # Both pipes at once: a child blocked on a full stderr would never finish stdout.
    readers = [
        threading.Thread(target=lambda s=stream, into=into: into.extend(s.read()), daemon=True)
        for stream, into in ((proc.stdout, out), (proc.stderr, err))
    ]
    for reader in readers:
        reader.start()
    try:
        for reader in readers:
            reader.join(max(0.0, until - time.monotonic()))
            if reader.is_alive():
                raise subprocess.TimeoutExpired("the isolation test", seconds)
        proc.wait(max(0.0, until - time.monotonic()))
    except subprocess.TimeoutExpired:
        subprocess.run(  # noqa: S603, S607 -- our own child
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False
        )
        raise
    return bytes(out), bytes(err)


def _run_self_test(state_dir: Path, python: Path, runtime: Sequence[Path]) -> SelfTest:
    state_dir.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="isolation-test-", dir=state_dir)).resolve()
    inside, outside = base / "inside", base / "outside"
    inside.mkdir()
    outside.mkdir()
    (outside / "secret.txt").write_text("x", encoding="utf-8")
    script = inside / "probe.py"
    script.write_text(_PROBE, encoding="utf-8")
    isolation = Isolation(state_dir, writable=(inside,), runtime=tuple(runtime), network=False)
    try:
        try:
            proc = start(
                [str(python), "-I", str(script), str(inside), str(outside)],
                str(inside),
                {**child_env(), "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"},
                isolation,
            )
            out, err = _output_of(proc, _SELF_TEST_SECONDS)
        except (ContainerUnavailable, OSError, subprocess.TimeoutExpired) as exc:
            return SelfTest(False, "start a script in isolation", str(exc)[:300])
        rows = {}
        for line in out.decode("utf-8", "replace").splitlines():
            try:
                row = json.loads(line)
                rows[row["check"]] = row
            except (ValueError, KeyError):
                continue
        if not rows:
            text = err.decode("utf-8", "replace").strip()
            return SelfTest(False, "start a script in isolation", text[-300:])
        for check, want in _EXPECTED.items():
            row = rows.get(check)
            if row is None or row["ok"] != want:
                detail = "" if row is None else str(row.get("detail", ""))
                return SelfTest(False, check, detail[:300])
        return SelfTest(True)
    finally:
        FolderGrants(state_dir).revoke(inside)
        shutil.rmtree(base, ignore_errors=True)
