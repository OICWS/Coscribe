"""The AppContainer a script runs in (`tools/exec/isolation.py`). The registry tests run
everywhere with `icacls` faked; the `windows` ones start real containers."""

import json
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from threading import Barrier

import pytest

from coscribe.runtime import Environments
from coscribe.tools.exec import (
    Capabilities,
    CapabilityOff,
    FolderGrants,
    Isolation,
    IsolationRefused,
    RunningCommand,
    SelfTest,
    isolation,
    isolation_status,
    self_test,
)
from coscribe.tools.exec._appcontainer import NETWORK_CAPABILITIES, ContainerUnavailable
from tests.environment_helpers import in_environment

windows = pytest.mark.skipif(sys.platform != "win32", reason="AppContainer is Windows only")


@pytest.fixture
def fake_icacls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []

    def run(*args: str) -> bool:
        calls.append(args)
        return True

    monkeypatch.setattr(isolation, "_icacls", run)
    monkeypatch.setattr(isolation._appcontainer, "capability_sid", lambda name: f"S-{name}")
    return calls


def test_a_folder_is_granted_once(tmp_path: Path, fake_icacls: list[tuple[str, ...]]) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    grants = FolderGrants(tmp_path / "state")
    name, ok = grants.ensure(folder, "write")
    assert ok and name.endswith(".write")
    assert FolderGrants(tmp_path / "state").ensure(folder, "write") == (name, True)
    assert len(fake_icacls) == 1
    assert fake_icacls[0][1:] == ("/grant", f"*S-{name}:(OI)(CI)(RX,W)")


def test_read_and_write_are_separate_capabilities(
    tmp_path: Path, fake_icacls: list[tuple[str, ...]]
) -> None:
    grants = FolderGrants(tmp_path / "state")
    read, _ = grants.ensure(tmp_path, "read")
    write, _ = grants.ensure(tmp_path, "write")
    assert read != write
    assert fake_icacls[0][2].endswith("(RX)")


def test_a_folder_made_again_is_granted_again(
    tmp_path: Path, fake_icacls: list[tuple[str, ...]]
) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    grants = FolderGrants(tmp_path / "state")
    grants.ensure(folder, "write")
    # What a folder deleted and made again looks like: another creation time.
    entry = next(iter(grants._grants.values()))
    entry.folder_id = -1.0
    grants.ensure(folder, "write")
    assert len(fake_icacls) == 2


def test_a_failed_grant_is_not_recorded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(isolation, "_icacls", lambda *args: False)
    monkeypatch.setattr(isolation._appcontainer, "capability_sid", lambda name: "S-x")
    grants = FolderGrants(tmp_path / "state")
    assert grants.ensure(tmp_path, "read")[1] is False
    assert FolderGrants(tmp_path / "state").entries() == []


def test_a_crash_during_the_grant_leaves_an_entry_to_revoke(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(isolation._appcontainer, "capability_sid", lambda name: "S-x")

    def crash(*args: str) -> bool:
        raise KeyboardInterrupt

    monkeypatch.setattr(isolation, "_icacls", crash)
    with pytest.raises(KeyboardInterrupt):
        FolderGrants(tmp_path / "state").ensure(tmp_path, "write")
    removed: list[tuple[str, ...]] = []
    monkeypatch.setattr(isolation, "_icacls", lambda *args: removed.append(args) or True)
    after_restart = FolderGrants(tmp_path / "state")
    assert after_restart.entries() == [(str(tmp_path.resolve()), "write")]
    for path, _access in after_restart.entries():
        after_restart.revoke(Path(path))
    assert removed == [(str(tmp_path.resolve()), "/remove:g", "*S-x")]
    assert FolderGrants(tmp_path / "state").entries() == []


def test_only_the_scratch_access_carries_delete(
    tmp_path: Path, fake_icacls: list[tuple[str, ...]]
) -> None:
    grants = FolderGrants(tmp_path / "state")
    scratch, _ = grants.ensure(tmp_path, "scratch")
    write, _ = grants.ensure(tmp_path, "write")
    assert scratch.endswith(".scratch") and scratch != write
    assert [c[2].rsplit(":", 1)[1] for c in fake_icacls] == ["(OI)(CI)(RX,W,D)", "(OI)(CI)(RX,W)"]
    grants.revoke(tmp_path)
    assert FolderGrants(tmp_path / "state").entries() == []


def test_failed_input_grant_refuses_launch_without_granting_the_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_icacls: list[tuple[str, ...]]
) -> None:
    scratch = isolation.new_scratch_dir(tmp_path, "run_")
    spec = Isolation(tmp_path).with_run_inputs(scratch)
    monkeypatch.setattr(isolation, "_icacls", lambda *args: False)
    with pytest.raises(IsolationRefused, match="this run"):
        isolation.capabilities_for(spec)
    assert FolderGrants(tmp_path).entries() == []


def test_a_run_holds_its_scratch_folder_with_delete_and_its_folders_without(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_icacls: list[tuple[str, ...]]
) -> None:
    state, work = tmp_path / "state", tmp_path / "work"
    work.mkdir()
    python = isolation.venv_python(state / "script-env")
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    monkeypatch.setattr(isolation, "available", lambda: True)
    monkeypatch.setattr(isolation, "self_test", lambda *a, **k: SelfTest(True, "", ""))
    monkeypatch.setattr(isolation, "venv_runtime", lambda venv: ())
    run = isolation.new_scratch_dir(state, "run_")
    spec = isolation.for_scripts(state, writable=[work])
    assert spec is not None
    assert spec.writable == (work,)
    assert spec.scratch == (isolation.scratch_root(state),)
    names, _ = isolation.capabilities_for(spec.with_run_inputs(run))
    assert isolation.capability_name(Isolation.script_inputs(run), "read") in names
    assert isolation.capability_name(state / "script-inputs", "read") not in names
    assert names[:2] == [
        isolation.capability_name(work, "write"),
        isolation.capability_name(isolation.scratch_root(state), "scratch"),
    ]


def test_revoke_takes_both_accesses_off_one_folder_only(
    tmp_path: Path, fake_icacls: list[tuple[str, ...]]
) -> None:
    kept, dropped = tmp_path / "kept", tmp_path / "dropped"
    kept.mkdir()
    dropped.mkdir()
    grants = FolderGrants(tmp_path / "state")
    grants.ensure(kept, "write")
    grants.ensure(dropped, "read")
    grants.ensure(dropped, "write")
    grants.revoke(dropped)
    assert FolderGrants(tmp_path / "state").entries() == [(str(kept.resolve()), "write")]
    assert [c[1] for c in fake_icacls[3:]] == ["/remove:g", "/remove:g"]


def test_the_sweep_keeps_the_folders_in_use_and_what_interpreters_read(
    tmp_path: Path, fake_icacls: list[tuple[str, ...]]
) -> None:
    state = tmp_path / "state"
    used, removed, venv = tmp_path / "used", tmp_path / "removed", state / "script-env"
    for folder in (used, removed, venv):
        folder.mkdir(parents=True)
    grants = FolderGrants(state)
    for folder, access in ((used, "write"), (removed, "write"), (venv, "read")):
        grants.ensure(folder, access)
    assert isolation.sweep_folder_grants(state, [used]) == [str(removed.resolve())]
    assert sorted(p for p, _ in FolderGrants(state).entries()) == sorted(
        [str(used.resolve()), str(venv.resolve())]
    )
    assert isolation.sweep_folder_grants(state, [used]) == []
    # At uninstall every grant goes.
    assert len(isolation.sweep_folder_grants(state, None)) == 2
    assert FolderGrants(state).entries() == []


def test_a_folder_that_is_gone_leaves_the_registry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "gone"
    folder.mkdir()
    monkeypatch.setattr(isolation._appcontainer, "capability_sid", lambda name: "S-x")
    monkeypatch.setattr(isolation, "_icacls", lambda *args: True)
    grants = FolderGrants(tmp_path / "state")
    grants.ensure(folder, "write")
    folder.rmdir()
    # icacls fails on a missing path; the entry must still go.
    monkeypatch.setattr(isolation, "_icacls", lambda *args: False)
    grants.revoke(folder)
    assert grants.entries() == []


def test_a_run_holds_its_folders_and_the_network_only_when_on(
    tmp_path: Path, fake_icacls: list[tuple[str, ...]]
) -> None:
    work, ref, venv = tmp_path / "work", tmp_path / "ref", tmp_path / "venv"
    for folder in (work, ref, venv):
        folder.mkdir()
    spec = Isolation(
        tmp_path / "state",
        writable=(work,),
        readable=(ref, tmp_path / "missing"),
        runtime=(venv,),
        network=False,
    )
    names, failed = isolation.capabilities_for(spec)
    assert names == [
        isolation.capability_name(work, "write"),
        isolation.capability_name(ref, "read"),
        isolation.capability_name(venv, "read"),
    ]
    assert failed == []
    names, _ = isolation.capabilities_for(
        Isolation(tmp_path / "state", writable=(work,), network=True)
    )
    assert names[1:] == list(NETWORK_CAPABILITIES)


@pytest.fixture
def failed_machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A Windows machine whose self-test failed, as seen by `for_scripts`."""
    state = tmp_path / "state"
    python = isolation.venv_python(state / "script-env")
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    monkeypatch.setattr(isolation, "available", lambda: True)
    monkeypatch.setattr(
        isolation, "self_test", lambda *a, **k: SelfTest(False, "read outside", "read it")
    )
    return state


def test_a_failed_self_test_refuses_scripts_unless_the_conversation_allows_it(
    failed_machine: Path, tmp_path: Path
) -> None:
    def run(thread_id: str | None) -> Isolation | None:
        return isolation.for_scripts(failed_machine, writable=[tmp_path], thread_id=thread_id)

    with pytest.raises(IsolationRefused, match="this conversation's environment"):
        run("t1")
    with pytest.raises(IsolationRefused):
        run(None)
    env_id = in_environment(failed_machine, "t1", unisolated=True)
    assert run("t1") is None
    with pytest.raises(IsolationRefused):
        run("t2")
    Environments(failed_machine).update(env_id, {"unisolated": False}, set())
    with pytest.raises(IsolationRefused):
        run("t1")


def test_the_status_runs_the_check_only_when_asked(failed_machine: Path) -> None:
    assert isolation_status(failed_machine)["state"] == "untested"
    assert isolation_status(failed_machine, run=True) == {
        "state": "failed",
        "failed": "read outside",
        "detail": "read it",
    }


def test_a_run_folder_is_new_each_time_and_a_taken_name_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = iter(["aa", "aa", "bb"])
    monkeypatch.setattr(isolation.secrets, "token_hex", lambda n: next(names))
    first = isolation.new_scratch_dir(tmp_path, "run_")
    second = isolation.new_scratch_dir(tmp_path, "run_")
    assert first.parent == isolation.scratch_root(tmp_path)
    assert (first.name, second.name) == ("run_aa", "run_bb")
    assert first.is_dir() and second.is_dir()


@pytest.mark.skipif(sys.platform == "win32", reason="the fallback off Windows")
def test_off_windows_isolation_is_unavailable(tmp_path: Path) -> None:
    assert not isolation.available()
    assert self_test(tmp_path, Path(sys.executable), ()).failed == "not Windows"
    assert isolation_status(tmp_path)["state"] == "unsupported"
    with pytest.raises(ContainerUnavailable):
        RunningCommand([sys.executable, "-c", "pass"], str(tmp_path), {}, Isolation(tmp_path))


# ---- Real containers ---------------------------------------------------------------------


_PROBE = r"""
import json, os, socket, subprocess, sys
work, ref, outside = sys.argv[1:4]
def check(name, fn):
    try:
        fn()
        ok = True
    except Exception:
        ok = False
    print(json.dumps({name: ok}), flush=True)
def write(path):
    with open(path, "w") as fh:
        fh.write("x")
def child_write(path):
    code = f"open({path!r}, 'w').write('x')"
    subprocess.run([sys.executable, "-c", code], check=True, capture_output=True)
check("write work", lambda: write(os.path.join(work, "new.txt")))
check("overwrite work", lambda: write(os.path.join(work, "existing.txt")))
check("delete in work", lambda: os.remove(os.path.join(work, "existing.txt")))
check("rename in work", lambda: os.rename(os.path.join(work, "new.txt"), work + "/r.txt"))
check("read ref", lambda: open(os.path.join(ref, "input.txt")).read())
check("write ref", lambda: write(os.path.join(ref, "new.txt")))
check("read outside", lambda: open(os.path.join(outside, "secret.txt")).read())
check("write outside", lambda: write(os.path.join(outside, "new.txt")))
check("child writes work", lambda: child_write(os.path.join(work, "child.txt")))
check("child writes outside", lambda: child_write(os.path.join(outside, "child.txt")))
check("network", lambda: socket.create_connection(("1.1.1.1", 443), timeout=3).close())
print("to stderr", file=sys.stderr, flush=True)
"""


@pytest.fixture
def folders(tmp_path: Path) -> Iterator[tuple[Path, Path, Path, Path]]:
    state = tmp_path / "state"
    work, ref, outside = tmp_path / "work", tmp_path / "ref", tmp_path / "outside"
    for folder in (work, ref, outside):
        folder.mkdir()
    (work / "existing.txt").write_text("old", encoding="utf-8")
    (ref / "input.txt").write_text("ref", encoding="utf-8")
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    # Its own folder: a grant on tmp_path would reach `outside` through inheritance.
    (tmp_path / "probe").mkdir()
    (tmp_path / "probe" / "probe.py").write_text(_PROBE, encoding="utf-8")
    yield state, work, ref, outside
    _revoke_all(state)


def _revoke_all(state: Path) -> None:
    # The interpreter's folders stay granted: their ACE belongs to the folder, not to this
    # state, and the script tools in other workers make their venvs from the same Python.
    shared = {os.path.normcase(str(p)) for p in _runtime()}
    grants = FolderGrants(state)
    for path in {path for path, _access in grants.entries()}:
        if os.path.normcase(path) not in shared:
            grants.revoke(Path(path))


def _runtime() -> tuple[Path, ...]:
    return tuple({Path(sys.base_prefix).resolve(), Path(sys.prefix).resolve()})


@windows
def test_a_script_is_held_to_its_folders(folders: tuple[Path, ...], tmp_path: Path) -> None:
    state, work, ref, outside = folders
    probe = tmp_path / "probe"
    spec = Isolation(
        state, writable=(work,), readable=(ref,), runtime=(*_runtime(), probe), network=False
    )
    # No site packages needed. Editable .pth files point outside the container.
    argv = [sys.executable, "-S", str(probe / "probe.py"), str(work), str(ref), str(outside)]
    command = RunningCommand(argv, str(work), dict(os.environ), spec)
    assert command.wait(120) == "exited"
    rows: dict[str, bool] = {}
    for line in command.stdout_text().splitlines():
        rows.update(json.loads(line))
    assert rows == {
        "write work": True,
        "overwrite work": True,
        "delete in work": False,
        "rename in work": False,
        "read ref": True,
        "write ref": False,
        "read outside": False,
        "write outside": False,
        "child writes work": True,
        "child writes outside": False,
        "network": False,
    }, command.stderr_text()
    assert isolation.quiet_stderr(command.stderr_text()).strip() == "to stderr"
    assert command.returncode == 0
    assert sorted(p.name for p in outside.iterdir()) == ["secret.txt"]


_TEMP_USER = r"""
import os, sys, tempfile
with tempfile.NamedTemporaryFile() as fh:
    fh.write(b"x")
with tempfile.TemporaryDirectory() as folder:
    open(os.path.join(folder, "a.txt"), "w").write("x")
print(tempfile.gettempdir())
"""


@windows
def test_temp_files_work_in_the_scratch_folder_and_none_land_in_the_workspace(
    folders: tuple[Path, ...], tmp_path: Path
) -> None:
    state, work, _ref, _outside = folders
    scratch = isolation.scratch_root(state)
    run_dir = scratch / "run"
    run_dir.mkdir()
    from coscribe.tools.exec import write_python_wrapper

    # Exercise the same tempfile setup as a contained run, with this interpreter.
    probe = tmp_path / "probe"
    wrapper, config = write_python_wrapper(probe, [str(run_dir)])
    script = probe / "temp.py"
    script.write_text(_TEMP_USER, encoding="utf-8")
    spec = Isolation(state, writable=(work,), scratch=(scratch,), runtime=(*_runtime(), probe))
    env = {**os.environ, "TEMP": str(run_dir), "TMP": str(run_dir)}
    argv = [sys.executable, "-I", str(wrapper), str(config), str(script)]
    command = RunningCommand(argv, str(work), env, spec)
    assert command.wait(120) == "exited"
    assert command.returncode == 0, command.stderr_text()
    assert Path(command.stdout_text().strip()).resolve() == run_dir.resolve()
    assert sorted(p.name for p in work.iterdir()) == ["existing.txt"]
    assert list(run_dir.iterdir()) == []


@windows
def test_a_script_using_temp_files_leaves_nothing_in_the_workspace(tmp_path: Path) -> None:
    from coscribe.tools.exec import build_script_tools

    workspace, state = tmp_path / "ws", tmp_path / "state"
    workspace.mkdir()
    try:
        (run,) = build_script_tools(workspace, state)
        result = run(script=_TEMP_USER, description="temp files")
        assert result.get("exit_code") == 0, result
        assert list(workspace.iterdir()) == []
    finally:
        _revoke_all(state)


@windows
def test_a_stop_ends_the_container_and_its_children(folders: tuple[Path, ...]) -> None:
    state, work, _ref, _outside = folders
    code = (
        "import subprocess, sys, time\n"
        "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'])\n"
        "print(c.pid, flush=True)\n"
        "time.sleep(300)\n"
    )
    spec = Isolation(state, writable=(work,), runtime=_runtime())
    command = RunningCommand([sys.executable, "-c", code], str(work), dict(os.environ), spec)
    deadline = time.monotonic() + 60
    while not command.stdout_text().strip() and time.monotonic() < deadline:
        time.sleep(0.2)
    child = int(command.stdout_text().split()[0])
    command.kill()
    command.wait_exit(30)
    time.sleep(1)
    listed = subprocess.run(
        ["tasklist", "/FI", f"PID eq {child}", "/NH"], capture_output=True, text=True, check=False
    ).stdout
    assert str(child) not in listed


def test_pre_mutex_probe_result_is_rechecked_once_and_failure_still_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    python = isolation.venv_python(tmp_path / "script-env")
    python.parent.mkdir(parents=True)
    python.touch()
    monkeypatch.setattr(isolation, "available", lambda: True)
    monkeypatch.setattr(isolation, "_tested", {})
    old = {**isolation._machine_key(python), "probe": "1"}
    cached = {"key": old, "result": vars(SelfTest(False, "start a script in isolation"))}
    (tmp_path / "isolation-self-test.json").write_text(json.dumps(cached), encoding="utf-8")
    calls = []

    def probe(state: Path, executable: Path, runtime: list[Path]) -> SelfTest:
        calls.append(executable)
        return SelfTest(False, "read outside")

    monkeypatch.setattr(isolation, "_run_self_test", probe)
    for _ in range(2):
        with pytest.raises(IsolationRefused):
            isolation.for_scripts(tmp_path, writable=[tmp_path])
    assert calls == [python]
    assert isolation_status(tmp_path)["failed"] == "read outside"


@pytest.mark.parametrize("stream", ["stdout", "stderr", "neither"])
def test_a_test_process_that_never_ends_fails_the_test_in_time(
    stream: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It hangs with a pipe open, or after closing both."""
    close = {"stdout": "os.close(2)", "stderr": "os.close(1)", "neither": "os.close(1);os.close(2)"}
    started: list[subprocess.Popen[bytes]] = []

    def hang(*_: object) -> subprocess.Popen[bytes]:
        code = f"import os,time;{close[stream]};time.sleep(60)"
        proc = subprocess.Popen(
            [sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        started.append(proc)
        return proc

    stopped = []

    def stop(argv: list[str], **_: object) -> None:
        stopped.append(argv)
        started[0].kill()

    monkeypatch.setattr(isolation, "start", hang)
    monkeypatch.setattr(isolation, "_SELF_TEST_SECONDS", 1.0)
    monkeypatch.setattr(isolation.subprocess, "run", stop)
    before = time.monotonic()
    result = isolation._run_self_test(tmp_path, Path(sys.executable), [])
    assert time.monotonic() - before < 20
    assert (result.ok, result.failed) == (False, "start a script in isolation")
    assert "timed out" in result.detail
    assert stopped == [["taskkill", "/F", "/T", "/PID", str(started[0].pid)]]
    assert not list(tmp_path.glob("isolation-test-*"))


def test_profile_lock_fails_closed_and_releases_only_owned_handles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import ctypes
    import runpy
    from unittest.mock import Mock

    from coscribe.tools.exec import _appcontainer

    # Exercise the Win32 failure paths without holding a real user's mutex
    # or corrupting their profile. Load a private copy with fake DLLs.
    kernel, user = Mock(), Mock()
    dlls = {"kernel32": kernel, "userenv": user}
    with monkeypatch.context() as patch:
        patch.setattr(sys, "platform", "win32")
        patch.setitem(sys.modules, "msvcrt", Mock())
        patch.setattr(ctypes, "WinDLL", lambda name, **kw: dlls.get(name, Mock()), raising=False)
        module = runpy.run_path(_appcontainer.__file__)

    sid = module["_container_sid"]
    failed = module["ContainerUnavailable"]
    kernel.CreateMutexW.return_value = 41
    kernel.WaitForSingleObject.return_value = 258
    with pytest.raises(failed, match="Timed out"):
        sid()
    user.CreateAppContainerProfile.assert_not_called()
    kernel.ReleaseMutex.assert_not_called()
    kernel.CloseHandle.assert_called_once_with(41)

    # After an abandoned mutex we own the lock, but an invalid profile
    # still prevents launch. Release it even when the API fails.
    kernel.WaitForSingleObject.return_value = 0x80
    user.CreateAppContainerProfile.return_value = -1
    with pytest.raises(failed, match="HRESULT"):
        sid()
    kernel.ReleaseMutex.assert_called_once_with(41)
    assert kernel.CloseHandle.call_count == 2

    def derive(name: str, target: object) -> int:
        ctypes.cast(target, ctypes.POINTER(ctypes.c_void_p))[0] = 123
        return 0

    kernel.WaitForSingleObject.return_value = 0
    user.CreateAppContainerProfile.return_value = module["_ALREADY_EXISTS"]
    user.DeriveAppContainerSidFromAppContainerName.side_effect = derive
    assert sid() == sid() == 123
    assert kernel.CreateMutexW.call_count == kernel.CloseHandle.call_count == 3
    assert kernel.ReleaseMutex.call_count == 2


def _probe_worker(state: Path, profile: str, barrier: Barrier) -> None:
    from coscribe.tools.exec import _appcontainer

    # Each child has its own memo and state folder. Meet after the ACL grants,
    # just before all four workers try the same unused profile name.
    _appcontainer.PROFILE = profile
    original = _appcontainer._container_sid

    def together() -> int:
        barrier.wait(60)
        return original()

    _appcontainer._container_sid = together
    result = self_test(state, Path(sys.executable), _runtime())
    assert result.ok, result


@windows
def test_concurrent_first_probes_share_one_appcontainer_profile(tmp_path: Path) -> None:
    import ctypes
    import multiprocessing
    import uuid

    profile = "coscribe.test." + uuid.uuid4().hex
    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(4)
    workers = [
        ctx.Process(target=_probe_worker, args=(tmp_path / str(i), profile, barrier))
        for i in range(4)
    ]
    try:
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(120)
        assert [worker.exitcode for worker in workers] == [0] * len(workers)
    finally:
        for worker in workers:
            if worker.is_alive():
                worker.kill()
                worker.join()
        ctypes.WinDLL("userenv").DeleteAppContainerProfile(profile)


@windows
def test_the_self_test_passes_and_is_cached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The process memo is keyed by machine, not state directory. Start cold even if
    # another test with the same interpreter already warmed this worker.
    monkeypatch.setattr(isolation, "_tested", {})
    state = tmp_path / "state"
    try:
        result = self_test(state, Path(sys.executable), _runtime())
        assert result.ok, result
        cached = json.loads((state / "isolation-self-test.json").read_text(encoding="utf-8"))
        assert cached["result"]["ok"] is True
        isolation._tested.clear()  # Read the file on the second call.
        assert self_test(state, Path(sys.executable), _runtime()) == result
        # Only the runtime folders stay granted; the test's own folders are revoked.
        assert {access for _path, access in FolderGrants(state).entries()} == {"read"}
    finally:
        _revoke_all(state)


@windows
def test_revoking_takes_the_ace_off(folders: tuple[Path, ...]) -> None:
    state, work, _ref, _outside = folders
    grants = FolderGrants(state)
    name, ok = grants.ensure(work, "write")
    assert ok
    sid = isolation._appcontainer.capability_sid(name)
    acl = subprocess.run(["icacls", str(work)], capture_output=True, text=True, check=False)
    assert sid in acl.stdout
    grants.revoke(work)
    acl = subprocess.run(["icacls", str(work)], capture_output=True, text=True, check=False)
    assert sid not in acl.stdout


@windows
def test_a_run_folder_carries_the_scratch_grant(folders: tuple[Path, ...]) -> None:
    # tempfile.mkdtemp on Python 3.13+ gives its folder an owner-only ACL that drops this ACE.
    state = folders[0]
    scratch = isolation.scratch_root(state)
    name, ok = FolderGrants(state).ensure(scratch, "scratch")
    assert ok
    run_dir = isolation.new_scratch_dir(state, "coscribe_script_")
    acl = subprocess.run(["icacls", str(run_dir)], capture_output=True, text=True, check=False)
    assert isolation._appcontainer.capability_sid(name) in acl.stdout


# ---- The tools ---------------------------------------------------------------------------


@windows
async def test_the_script_tools_run_contained(tmp_path: Path) -> None:
    from coscribe.tools.bookkeeping.background_tasks import build_background_task_tools
    from coscribe.tools.exec import build_script_tools

    workspace, reference, outside = tmp_path / "ws", tmp_path / "ref", tmp_path / "outside"
    for folder in (workspace, reference, outside):
        folder.mkdir()
    (workspace / "old.txt").write_text("old", encoding="utf-8")
    (reference / "input.txt").write_text("ref", encoding="utf-8")
    state = tmp_path / "state"
    try:
        (run,) = build_script_tools(workspace, state, extra_readable=[reference])
        script = (
            "import os\n"
            f"print(open({str(reference / 'input.txt')!r}).read())\n"
            "open('new.txt', 'w').write('x')\n"
            f"open({str(outside / 'x.txt')!r}, 'w').write('x')\n"
        )
        result = run(script=script, description="probe")
        assert "ref" in str(result["stdout"])
        assert (workspace / "new.txt").exists() and not (outside / "x.txt").exists()
        assert "ran isolated" in str(result["stderr"]), result

        removed = run(script="import os\nos.remove('old.txt')\n", description="delete")
        assert (workspace / "old.txt").exists()
        assert "DeleteFile" in str(removed["stderr"]), removed

        # Isolated scripts don't make a command safe: it needs the sandbox or a second yes.
        Capabilities(state).set("commands", True)
        tools = {
            tool.__name__: tool for tool in build_background_task_tools("t1", workspace, state)
        }
        with pytest.raises(CapabilityOff, match="sandbox"):
            await tools["RunCommandInBackground"](
                command=f'echo x > "{outside / "shell.txt"}"', description="write outside"
            )
        assert not (outside / "shell.txt").exists()
    finally:
        _revoke_all(state)


@windows
def test_a_script_makes_its_allowed_folder_without_seeing_the_ones_above(tmp_path: Path) -> None:
    from coscribe.tools.exec import build_script_tools

    workspace, download = tmp_path / "ws", tmp_path / "outer" / "download"
    workspace.mkdir()
    download.mkdir(parents=True)
    state = tmp_path / "state"
    try:
        (run,) = build_script_tools(workspace, state, extra_writable=[download])
        script = (
            "import os\n"
            f"os.makedirs({str(download)!r}, exist_ok=True)\n"
            f"open({str(download / 'a.txt')!r}, 'w').write('x')\n"
        )
        result = run(script=script, description="download")
        assert not result.get("blocked_write"), result
        assert (download / "a.txt").read_text() == "x"
    finally:
        _revoke_all(state)


def test_a_command_line_is_refused_in_the_container(tmp_path: Path) -> None:
    with pytest.raises(IsolationRefused, match="RunScriptInBackground"):
        isolation.start("dir /b", str(tmp_path), {}, Isolation(tmp_path))


def test_node_keeps_the_script_path_it_was_given_in_the_container(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[list[str]] = []
    monkeypatch.setattr(isolation, "capabilities_for", lambda iso: ([], []))
    monkeypatch.setattr(
        isolation._appcontainer, "start", lambda argv, cwd, env, caps: started.append(list(argv))
    )

    isolation.start([r"C:\node\node.exe", "s.js"], str(tmp_path), {}, Isolation(tmp_path))
    isolation.start(["python.exe", "s.py"], str(tmp_path), {}, Isolation(tmp_path))

    assert started == [
        [r"C:\node\node.exe", "--preserve-symlinks", "--preserve-symlinks-main", "s.js"],
        ["python.exe", "s.py"],
    ]


def test_the_test_makes_the_script_venv_first_and_says_when_it_cannot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_python(state_dir: Path) -> Path:
        raise RuntimeError("Could not create the script environment (tried: py).")

    monkeypatch.setattr(isolation, "available", lambda: True)
    monkeypatch.setattr(isolation, "ensure_script_env", no_python)
    assert isolation_status(tmp_path)["state"] == "untested"
    assert isolation_status(tmp_path, run=True) == {
        "state": "setup_failed",
        "failed": "",
        "detail": "Could not create the script environment (tried: py).",
    }


def test_a_venv_made_from_another_python_is_tested_again(tmp_path: Path) -> None:
    python = isolation.venv_python(tmp_path / "script-env")
    python.parent.mkdir(parents=True)
    config = tmp_path / "script-env" / "pyvenv.cfg"
    config.write_text("home = C:\\Python312\n", encoding="utf-8")
    first = isolation._machine_key(python)
    config.write_text("home = C:\\Users\\a\\miniconda3\n", encoding="utf-8")
    assert isolation._machine_key(python) != first


def test_the_line_python_3_13_prints_in_the_container_is_dropped() -> None:
    stderr = (
        "Failed to find real location of C:\\coscribe\\script-env\\Scripts\\python.exe\r\n"
        "Traceback (most recent call last):\n  ValueError: bad\n"
    )
    traceback = "Traceback (most recent call last):\n  ValueError: bad\n"
    assert isolation.quiet_stderr(stderr) == traceback


def test_the_container_gets_its_temp_folder_under_a_name_windows_leaves_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    envs: list[dict[str, str]] = []
    monkeypatch.setattr(isolation, "capabilities_for", lambda iso: ([], []))
    monkeypatch.setattr(
        isolation._appcontainer, "start", lambda argv, cwd, env, caps: envs.append(dict(env))
    )
    isolation.start(["python.exe", "s.py"], str(tmp_path), {"TEMP": "S"}, Isolation(tmp_path))
    isolation.start(["python.exe", "s.py"], str(tmp_path), {}, Isolation(tmp_path))
    assert envs == [{"TEMP": "S", "COSCRIBE_SCRATCH_TEMP": "S"}, {}]


def _prepared_python(state: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[list[Path], Path]:
    from coscribe.tools.bookkeeping import background_tasks

    monkeypatch.setattr(background_tasks, "ensure_script_env", lambda _: Path(sys.prefix))
    argv, _, scratch, _ = background_tasks._prepare_script("python", "print(42)", state, [], {})
    return [Path(arg) for arg in argv[1:]], scratch


def test_a_runs_script_wrapper_and_config_are_outside_scratch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inputs, scratch = _prepared_python(tmp_path, monkeypatch)
    assert {p.name for p in inputs} == {"script.py", "guard_runner.py", "guard.json"}
    assert all(p.is_file() and not p.is_relative_to(scratch.parent) for p in inputs)
    assert not list(scratch.iterdir())
    assert str(scratch) in json.loads((inputs[0].parent / "guard.json").read_text())["write"]
    Isolation.remove_run_dirs(scratch)
    assert not scratch.exists() and not inputs[0].parent.exists()


@windows
def test_container_reads_only_its_own_run_inputs_and_cannot_change_either(
    folders: tuple[Path, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    state, work, *_ = folders
    inputs, scratch = _prepared_python(state, monkeypatch)
    other, sibling = _prepared_python(state, monkeypatch)
    original = {p: p.read_bytes() for p in inputs + other}
    monkeypatch.setattr(isolation, "venv_python", lambda _: Path(sys.executable))
    monkeypatch.setattr(isolation, "self_test", lambda *a: SelfTest(True, "", ""))
    spec = isolation.for_scripts(state, writable=[work], runtime=_runtime())
    assert spec is not None
    # Give the sibling a real read grant before the probe tries its files.
    isolation.capabilities_for(spec.with_run_inputs(sibling))
    spec = spec.with_run_inputs(scratch)
    # No Python folder guard here. Windows itself must enforce both limits.
    probe = """
import sys
from pathlib import Path
from threading import Barrier
temp = Path(sys.argv[1]) / 'temp'
temp.write_bytes(b'temporary')
temp.unlink()
own, other = sys.argv[2:5], sys.argv[5:]
for name in own:
    assert Path(name).read_bytes()
for name in other:
    try:
        Path(name).read_bytes()
    except PermissionError:
        continue
    raise AssertionError(name)
for name in own + other:
    path = Path(name)
    try:
        path.write_bytes(b'changed')
    except PermissionError:
        continue
    raise AssertionError(path.name)
print('denied')
"""
    argv = [sys.executable, "-I", "-c", probe, str(scratch), *map(str, inputs + other)]
    command = RunningCommand(argv, str(work), dict(os.environ), spec)
    assert command.wait(120) == "exited"
    assert "denied" in command.stdout_text(), command.stderr_text()
    assert {p: p.read_bytes() for p in original} == original


def test_scoped_grants_are_private_and_ephemeral(
    tmp_path: Path, fake_icacls: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    scratch = isolation.new_scratch_dir(tmp_path, "edit_", private=True)
    spec = Isolation(tmp_path, scratch=(scratch,), network=False, edit_job=1)
    names, failed = isolation.capabilities_for(spec.with_run_inputs(scratch))
    assert names == [
        isolation.capability_name(scratch, "scratch"),
        isolation.capability_name(Isolation.script_inputs(scratch), "read"),
    ]
    assert not failed and not FolderGrants(tmp_path).entries()
    monkeypatch.setattr(isolation, "_icacls", lambda *_: False)
    with pytest.raises(IsolationRefused):
        isolation.capabilities_for(spec)


@windows
def test_edit_container_denies_a_direct_write_to_the_live_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from openpyxl import Workbook, load_workbook

    from coscribe.tools.exec import build_script_tools, scripts

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(isolation, "venv_runtime", lambda _: _runtime())
    for module in (isolation, scripts):
        monkeypatch.setattr(module, "venv_python", lambda _: Path(sys.executable))
    state, workspace = tmp_path / "state", tmp_path / "ws"
    workspace.mkdir()
    live = workspace / "live.xlsx"
    book = Workbook()
    book.active["A1"] = 1
    book.save(live)
    (run,) = build_script_tools(workspace, state, extra_writable=[tmp_path])
    result = run(
        script=f"""import openpyxl, subprocess, sys
child = subprocess.run([sys.executable, '-S', '-c', "open(" + repr({str(live)!r}) + ", 'r+b')"],
                       capture_output=True)
assert b'PermissionError' in child.stderr, child.stderr
book = openpyxl.load_workbook('live.xlsx')
book.active['A1'] = 2
book.save('live.xlsx')
""",
        path="live.xlsx",
        scope=[dict(sheet="Sheet", cell="A1", field="value", expected=2)],
        description="Update the private copy only",
    )
    assert result.get("files_written") == [live.name], result
    assert load_workbook(live).active["A1"].value == 2


@windows
def test_node_container_denies_the_live_file_and_publishes_the_private_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from base64 import b64encode
    from io import BytesIO

    from openpyxl import Workbook, load_workbook

    from coscribe.tools.exec import build_node_script_tools, node_scripts

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(isolation, "venv_runtime", lambda _: _runtime())
    monkeypatch.setattr(isolation, "venv_python", lambda _: Path(sys.executable))
    # Exercise the installed Node and real AppContainer without an npm install.
    monkeypatch.setattr(node_scripts, "ensure_node_env", lambda state: state / "node-env")
    state, workspace = tmp_path / "state", tmp_path / "ws"
    workspace.mkdir()
    live = workspace / "live.xlsx"
    book = Workbook()
    book.active["A1"] = 1
    book.save(live)
    book.active["A1"] = 2
    edited = BytesIO()
    book.save(edited)
    (run,) = build_node_script_tools(workspace, state, extra_writable=[tmp_path])
    result = run(
        script=f"""
const fs = require('fs')
try {{
    fs.openSync({json.dumps(str(live))}, 'r+')
    throw new Error('live document was writable')
}} catch (error) {{
    if (!['ERR_ACCESS_DENIED', 'EACCES', 'EPERM'].includes(error.code)) throw error
}}
fs.writeFileSync('live.xlsx', Buffer.from('{b64encode(edited.getvalue()).decode()}', 'base64'))
""",
        path=live.name,
        scope=[dict(sheet="Sheet", cell="A1", field="value", expected=2)],
        description="Update the private copy only",
    )
    assert result.get("files_written") == [live.name], result
    assert result["receipt"]["outcome"] == "verified"
    assert load_workbook(live).active["A1"].value == 2


@windows
@pytest.mark.parametrize("language", ["python", "node"])
def test_ordinary_script_can_read_and_create_but_not_overwrite_documents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, language: str
) -> None:
    from coscribe.tools.exec import (
        build_node_script_tools,
        build_script_tools,
        node_scripts,
        scripts,
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(isolation, "venv_runtime", lambda _: _runtime())
    for module in (isolation, scripts):
        monkeypatch.setattr(module, "venv_python", lambda _: Path(sys.executable))
    monkeypatch.setattr(node_scripts, "ensure_node_env", lambda state: state / "node-env")
    monkeypatch.setattr(scripts, "ensure_script_env", lambda state: state / "script-env")
    state, workspace = tmp_path / "state", tmp_path / "ws"
    workspace.mkdir()
    (workspace / "docs").mkdir()
    live = workspace / "docs/report.PDF"
    live.write_bytes(b"keep")
    other = workspace / "other.xlsx"
    other.write_bytes(b"original")
    if language == "python":
        (run,) = build_script_tools(workspace, state)
        create = "open('new.pdf', 'wb').write(open('docs/report.PDF', 'rb').read())"
        overwrite = "open('other.xlsx', 'wb').write(b'wrong')"
    else:
        (run,) = build_node_script_tools(workspace, state)
        create = "require('fs').copyFileSync('docs/report.PDF', 'new.pdf')"
        overwrite = "require('fs').writeFileSync('other.xlsx', 'wrong')"
    result = run(script=create, description="Copy the report")
    assert result["exit_code"] == 0 and result["files_created"] == ["new.pdf"], result
    assert (workspace / "new.pdf").read_bytes() == b"keep"
    refused = run(script=overwrite, description="Overwrite without a scope")
    assert refused["exit_code"] != 0, refused
    assert "path and scope" in refused["stderr"]
    assert live.read_bytes() == b"keep" and other.read_bytes() == b"original"
    other.write_bytes(b"released")
