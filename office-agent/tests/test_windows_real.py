"""Checks that need the real Windows parts, not a fake of them: the Credential Manager, cmd and
PowerShell, taskkill, the Store python stub, resvg's font lookup, Codex's command sandbox.

They run in `.github/workflows/windows-more-checks.yml` only (COSCRIBE_WINDOWS_REAL=1), so a
failure here does not reset the nightly run of green nights in windows.yml (decision 0009)."""

from __future__ import annotations

import asyncio
import dataclasses
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from coscribe.code_runtime import ApprovalRequest, CodexThread, codex_model
from coscribe.code_runtime.install import ensure_codex
from coscribe.code_runtime.launch import CodexHost, launch_spec
from coscribe.code_runtime.thread import reads_only
from coscribe.runtime.hooks import run_hook
from coscribe.runtime.secrets import resolve_secret, service_name, store_secret
from coscribe.tools import _office_com
from coscribe.tools.bookkeeping.background_tasks import build_background_task_tools
from coscribe.tools.bookkeeping.subagent_tasks import build_subagent_task_tools
from coscribe.tools.exec import (
    Capabilities,
    bundled_sandbox,
    code_command_profile,
    command_sandbox,
    record_sandbox_setup,
    release_private_folders,
    run_as_administrator,
    sandbox_codex,
    sandbox_home,
    sandbox_setup_argv,
    sandbox_uninstall_argv,
    script_env,
    start_command,
    warm_up_sandbox,
)
from coscribe.tools.mcp import prepare_for_connect, validate_mcp_config

real = pytest.mark.skipif(
    sys.platform != "win32" or os.environ.get("COSCRIBE_WINDOWS_REAL") != "1",
    reason="needs a real Windows machine; set by windows-more-checks.yml",
)

_POWERSHELL = "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"


def _cmdkey_list() -> str:
    return subprocess.run(["cmdkey", "/list"], capture_output=True, text=True, check=False).stdout


@real
def test_a_secret_goes_into_the_credential_manager_and_survives_a_new_process() -> None:
    import keyring

    ref = f"coscribe-check-{uuid.uuid4().hex}"
    try:
        stored = store_secret(ref, "s3cret-value")
        assert stored == {"keyring_ref": ref}, "store_secret fell back to plaintext"
        assert "WinVault" in type(keyring.get_keyring()).__name__
        assert ref in _cmdkey_list(), "the entry is not in Windows Credential Manager"
        assert resolve_secret(stored) == "s3cret-value"
        # The app is restarted: a separate process must read the same value.
        code = (
            "from coscribe.runtime.secrets import resolve_secret;"
            f"print(resolve_secret({{'keyring_ref': '{ref}'}}))"
        )
        out = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=True
        )
        assert out.stdout.strip() == "s3cret-value"
    finally:
        _forget(ref)


def _forget(ref: str) -> None:
    import keyring

    if keyring.get_password(service_name(), ref) is not None:
        keyring.delete_password(service_name(), ref)


@real
def test_an_entry_removed_behind_the_apps_back_is_reported_not_a_crash() -> None:
    ref = f"coscribe-check-{uuid.uuid4().hex}"
    stored = store_secret(ref, "gone-soon")
    assert isinstance(stored, dict)
    subprocess.run(["cmdkey", f"/delete:{service_name()}:{ref}"], capture_output=True, check=False)
    _forget(ref)

    with pytest.raises(RuntimeError, match="re-enter it via Settings"):
        resolve_secret(stored)


@real
def test_a_hook_runs_under_cmd_and_under_powershell() -> None:
    payload = {"tool": "Bash"}

    assert run_hook("exit 0", payload).allowed
    denied = run_hook("echo blocked by cmd 1>&2 & exit 3", payload)
    assert not denied.allowed and denied.reason == "blocked by cmd"

    # The payload reaches a PowerShell hook on stdin.
    read = (
        "$p = [Console]::In.ReadToEnd(); "
        "if ($p -notmatch 'Bash') { [Console]::Error.Write('no payload'); exit 4 }"
    )
    assert run_hook(f'powershell -NoProfile -Command "{read}"', payload).allowed
    refused = run_hook(
        "powershell -NoProfile -Command \"[Console]::Error.Write('no'); exit 5\"", payload
    )
    assert not refused.allowed and refused.reason == "no"


@real
def test_format_hex_returns_the_bytes_unscrambled_and_counts_as_a_read(tmp_path: Path) -> None:
    (tmp_path / "data.bin").write_bytes(bytes(range(16)))
    # No -Count: Windows PowerShell 5.1, the one every Windows has, lacks it (added in 6.1).
    script = "Format-Hex -LiteralPath data.bin"
    command = (
        f"{_POWERSHELL} -NoProfile -Command "
        f'"[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; {script}"'
    )

    result = subprocess.run(
        command, cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", check=True
    )

    assert "00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F" in result.stdout
    assert reads_only(command, str(tmp_path), tmp_path)


def _tools(tmp_path: Path, state: Path | None = None) -> dict[str, Any]:
    """The background tools; with `state`, one where the command sandbox is set up."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    state = state or tmp_path / "state"
    Capabilities(state).set("commands", True)
    Capabilities(state).set("commands_without_sandbox", True)
    tools = [
        *build_background_task_tools("t1", workspace, state),
        *build_subagent_task_tools("t1", state),
    ]
    return {t.__name__: t for t in tools}


@real
def test_run_as_starts_the_command_elevated_with_its_environment_and_keeps_its_output(
    tmp_path: Path,
) -> None:
    """The path a standard user's setup takes (the runner is an administrator, so setup itself
    skips it): the exit code, the environment and the output all come back."""
    log = tmp_path / "it's here" / "administrator.log"
    log.parent.mkdir()
    argv = ["cmd.exe", "/d", "/c", "echo home=%CODEX_HOME%& exit /b 3"]
    wrapped = command_sandbox._through_run_as(argv, {"CODEX_HOME": str(tmp_path)}, log)
    done = subprocess.run(wrapped, capture_output=True, text=True, timeout=120, check=False)
    assert done.returncode == 3, done.stdout + done.stderr
    assert log.read_text(encoding="utf-8-sig").strip() == f"home={tmp_path}"


@pytest.fixture(scope="module")
def sandboxed_state(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A state dir whose command sandbox is set up as Settings › Capabilities does it; the
    runner is an administrator, so Windows asks nobody."""
    state = tmp_path_factory.mktemp("sandbox-state")
    # The built-in sandbox where the job built it (#607), else the one that comes with Codex.
    codex = bundled_sandbox() or ensure_codex(state)
    assert run_as_administrator(sandbox_setup_argv(codex, state), state, 600) == ""
    record_sandbox_setup(state, codex)
    warm_up_sandbox(state)
    return state


async def _finished(tools: dict[str, Any], task_id: str) -> dict[str, Any]:
    for _ in range(600):
        result: dict[str, Any] = tools["CheckBackgroundTask"](task_id)
        if result["status"] != "running":
            return result
        await asyncio.sleep(0.1)
    raise AssertionError("the command did not finish")


def _alive(pid: int) -> bool:
    out = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, check=False
    ).stdout
    return str(pid) in out


@real
async def test_the_first_sandboxed_command_after_setup_runs(
    tmp_path: Path, sandboxed_state: Path
) -> None:
    tools = _tools(tmp_path, sandboxed_state)
    started = await tools["RunCommandInBackground"](command="whoami", description="first")
    result = await _finished(tools, started["task_id"])
    assert "codexsandbox" in result.get("output", "").lower(), result.get("output")


@real
@pytest.mark.parametrize("sandboxed", [False, True])
async def test_stopping_a_background_command_ends_its_whole_process_tree(
    sandboxed: bool, tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    state = request.getfixturevalue("sandboxed_state") if sandboxed else None
    tools = _tools(tmp_path, state)
    # In the workspace, the one folder a sandboxed command may write.
    pid_file = tmp_path / "workspace" / "child.pid"
    child = "import time; time.sleep(120)"
    parent = (
        "import subprocess, sys, time; "
        f"p = subprocess.Popen([sys.executable, '-c', '{child}']); "
        f"open(r'{pid_file}', 'w').write(str(p.pid)); time.sleep(120)"
    )
    command = f'whoami & "{sys.executable}" -c "{parent}"'

    started = await tools["RunCommandInBackground"](command=command, description="tree")
    # A sandboxed command's first run in a folder waits for Codex to grant it to the sandbox user.
    for _ in range(600):
        if pid_file.exists() and pid_file.read_text().strip():
            break
        await asyncio.sleep(0.1)
    task = tools["CheckBackgroundTask"](started["task_id"])
    assert pid_file.exists(), task.get("output")
    grandchild = int(pid_file.read_text())
    assert _alive(grandchild)
    assert tools["CheckBackgroundTask"](started["task_id"])["status"] == "running"

    await tools["TaskStop"](started["task_id"])
    for _ in range(100):
        if tools["CheckBackgroundTask"](started["task_id"])["status"] != "running":
            break
        await asyncio.sleep(0.1)
    for _ in range(100):
        if not _alive(grandchild):
            break
        await asyncio.sleep(0.1)

    assert tools["CheckBackgroundTask"](started["task_id"])["status"] == "killed"
    assert not _alive(grandchild), "taskkill /T left the child running"


@real
def test_a_timed_out_office_job_ends_only_the_program_com_started_for_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Python stands in for the office program: COM gives the program it starts `-Embedding`.
    monkeypatch.setitem(_office_com._IMAGES, "Stand.In", Path(sys.executable).name)
    sleep = [sys.executable, "-c", "import time; time.sleep(120)"]
    older = subprocess.Popen([*sleep, "-Embedding"])
    time.sleep(1.5)
    since = datetime.now(UTC)
    for_the_job = subprocess.Popen([*sleep, "-Embedding"])
    the_users = subprocess.Popen(sleep)
    try:
        _office_com._end_started_since("Stand.In", since)
        for_the_job.wait(timeout=30)
        assert _alive(older.pid), "a program that was running before the job was ended"
        assert _alive(the_users.pid), "a program not started by COM was ended"
    finally:
        for process in (older, for_the_job, the_users):
            process.kill()


@real
def test_a_python_that_is_only_the_store_stub_is_replaced_by_a_working_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The Store alias exits at once with 9009 and a message; a .cmd in front of the real
    # Python on PATH behaves the same for shutil.which and for running it.
    stub_dir = tmp_path / "stub"
    stub_dir.mkdir()
    (stub_dir / "python.cmd").write_text("@echo Python was not found 1>&2\n@exit /b 9009\n")
    monkeypatch.setenv("PATH", f"{stub_dir}{os.pathsep}{os.environ['PATH']}")

    chosen = script_env.resolve_python_command("python", None)

    assert chosen != "python"
    assert script_env.working_interpreters([chosen]) == [chosen]


def _stub_only_path(tmp_path: Path) -> str:
    """A PATH whose only `python` is a stand-in for the Store alias, and no `py` launcher."""
    stub_dir = tmp_path / "stub"
    stub_dir.mkdir()
    (stub_dir / "python.cmd").write_text("@echo Python was not found 1>&2\n@exit /b 9009\n")
    return f"{stub_dir}{os.pathsep}C:\\Windows\\System32"


@real
def test_a_connector_on_a_python_that_is_only_the_store_stub_says_what_to_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", _stub_only_path(tmp_path))
    config = validate_mcp_config({"type": "mcp", "name": "py", "command": "python"})

    assert script_env.working_interpreters(script_env.fallbacks_for_platform()) == []
    with pytest.raises(RuntimeError, match=r"Settings > Capabilities > Python for scripts"):
        prepare_for_connect(config, tmp_path / "state")


@real
def test_a_python_only_from_conda_once_picked_starts_the_connector(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conda_python = os.environ.get("COSCRIBE_TEST_CONDA_PYTHON", "")
    if not Path(conda_python).is_file():
        pytest.fail("COSCRIBE_TEST_CONDA_PYTHON is not set to an installed conda python.exe")
    monkeypatch.setenv("PATH", _stub_only_path(tmp_path))
    state = tmp_path / "state"
    state.mkdir()
    config = validate_mcp_config({"type": "mcp", "name": "py", "command": "python"})
    with pytest.raises(RuntimeError, match=r"Python for scripts"):
        prepare_for_connect(config, state)

    assert script_env.set_interpreter_override(state, conda_python)["success"]
    command = prepare_for_connect(config, state)["command"]

    assert Path(command) == Path(conda_python)
    # Started without `conda activate`, as the app starts it: its DLLs must still load.
    probe = subprocess.run(
        [command, "-c", "import ssl, sqlite3, json; print('ok')"],
        capture_output=True, text=True, check=False, env={**os.environ},
    )  # fmt: skip
    assert probe.stdout.strip() == "ok", probe.stderr


@real
def test_chinese_text_is_drawn_with_the_installed_yahei(tmp_path: Path) -> None:
    import resvg_py

    assert Path("C:/Windows/Fonts/msyh.ttc").is_file(), "Microsoft YaHei is not installed"
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="80">'
        '<text x="10" y="55" font-size="48" font-family="Microsoft YaHei">\u4e2d\u6587</text></svg>'
    )
    png = bytes(resvg_py.svg_to_bytes(svg_string=svg, width=200, background="#ffffff"))

    import io

    from PIL import Image

    image = Image.open(io.BytesIO(png)).convert("L")
    ink = sum(image.histogram()[:128])
    assert ink > 400, f"the text drew {ink} dark pixels: no font was found"


def test_a_script_without_node_installed_says_what_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.exec.node_env import ensure_node_env

    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    with pytest.raises(RuntimeError, match=r"node.*not found on PATH.*install Node\.js"):
        ensure_node_env(tmp_path / "state")


@real
async def test_a_sandboxed_command_writes_only_its_workspace_and_cannot_read_private_folders(
    tmp_path: Path, sandboxed_state: Path
) -> None:
    # A workspace in Documents, as a person's would be, with a file beside it, one on the
    # Desktop and one in AppData. Codex's setup lets its users read all of them; coscribe hides
    # them while Settings › Capabilities says so (the default), and shows them again when not.
    profile = Path(os.environ["USERPROFILE"])
    base = profile / "Documents" / f"coscribe-{uuid.uuid4().hex}"
    base.mkdir(parents=True)
    tools = _tools(base, sandboxed_state)
    outside = base / "outside"
    outside.mkdir()
    beside = outside / "secret.txt"
    beside.write_text("BESIDE-SECRET")
    tag = uuid.uuid4().hex
    desktop = profile / "Desktop" / f"coscribe-secret-{tag}.txt"
    # Beside the way down to the workspace: Documents itself is no longer denied whole.
    documents = profile / "Documents" / f"coscribe-secret-{tag}.txt"
    documents.write_text("DOCUMENTS-SECRET")
    roaming = Path(os.environ["APPDATA"]) / f"coscribe-secret-{tag}.txt"
    # Like .git-credentials or .netrc: a file at the profile's top, which Codex never opens.
    top = profile / f".coscribe-secret-{tag}"
    top.write_text("TOP-SECRET")
    desktop.parent.mkdir(exist_ok=True)
    desktop.write_text("DESKTOP-SECRET")
    roaming.write_text("ROAMING-SECRET")
    made = outside / "made.txt"
    connect = (
        "import tempfile; tempfile.TemporaryFile().close(); print('PY-RAN'); import socket; "
        "socket.create_connection(('1.1.1.1', 443), 5); print('NET-OPEN')"
    )
    reads = (
        f'type "{beside}" & type "{desktop}" & type "{roaming}" & type "{top}" & type "{documents}"'
    )
    # PowerShell can't start in a folder whose parents its user can't list (it falls back to C:\).
    where = "pwsh -NoProfile -Command \"'PWSH:' + (Get-Location).Path\" & "
    where += "powershell -NoProfile -Command \"'WINPS:' + (Get-Location).Path\""
    command = (
        f"whoami & echo inside> made.txt & {where} & {reads} & "
        f'echo outside> "{made}" & "{sys.executable}" -c "{connect}"'
    )

    async def run(line: str) -> str:
        started = await tools["RunCommandInBackground"](command=line, description="probe")
        return str((await _finished(tools, started["task_id"])).get("output", ""))

    try:
        output = await run(command)
        acls = _icacls(beside.parent, desktop.parent, roaming.parent)
        assert (base / "workspace" / "made.txt").read_text().strip() == "inside", output
        assert not made.exists(), output
        workspace = str(base / "workspace").lower()
        assert f"pwsh:{workspace}" in output.lower(), output
        assert f"winps:{workspace}" in output.lower(), output
        for secret in (
            "BESIDE-SECRET", "DESKTOP-SECRET", "ROAMING-SECRET", "TOP-SECRET", "DOCUMENTS-SECRET"
        ):  # fmt: skip
            assert secret not in output, output + acls
        assert "codexsandbox" in output.lower(), output
        # Its Temp is its own, so Python's tempfile works; the network is not Full, so offline.
        assert "PY-RAN" in output and "NET-OPEN" not in output, output

        Capabilities(sandboxed_state).set("commands_hide_private_folders", False)
        release_private_folders(sandboxed_state)
        shown = await run(reads)
        for secret in ("BESIDE-SECRET", "DESKTOP-SECRET", "ROAMING-SECRET"):
            assert secret in shown, shown + _icacls(beside.parent, desktop.parent, roaming.parent)
    finally:
        Capabilities(sandboxed_state).set("commands_hide_private_folders", True)
        desktop.unlink(missing_ok=True)
        documents.unlink(missing_ok=True)
        roaming.unlink(missing_ok=True)
        top.unlink(missing_ok=True)
        shutil.rmtree(base, ignore_errors=True)


def _icacls(*paths: Path) -> str:
    return "\n".join(
        subprocess.run(["icacls", str(p)], capture_output=True, text=True, check=False).stdout
        for p in paths
    )


@real
async def test_a_read_only_folder_and_a_program_inside_private_folders_stay_usable(
    tmp_path: Path, sandboxed_state: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The grants coscribe adds: a read-only folder in Documents and a program on PATH in
    # LOCALAPPDATA, both inside folders the profile denies.
    tag = uuid.uuid4().hex
    base = Path(os.environ["USERPROFILE"]) / "Documents" / f"coscribe-{tag}"
    # In a folder beside the workspace's, which is denied as the rest of Documents is.
    shelf = base.with_name(f"coscribe-shelf-{tag}")
    workspace, reference = base / "workspace", shelf / "reference"
    workspace.mkdir(parents=True)
    reference.mkdir(parents=True)
    (reference / "r.txt").write_text("REF-READ")
    program = Path(os.environ["LOCALAPPDATA"]) / f"coscribe-program-{tag}"
    program.mkdir()
    (program / "coscribe-hello.cmd").write_text("@echo HELLO-PROGRAM\r\n")
    Capabilities(sandboxed_state).set("commands", True)
    # The sandbox reads programs from the server's PATH, not the command's.
    monkeypatch.setenv("PATH", f"{program};{os.environ['PATH']}")
    env = dict(os.environ)
    folders = {"writable": [workspace], "readable": [reference]}

    try:
        proc = await start_command(
            sandboxed_state, "t-grants", workspace, folders,
            f'whoami & type "{reference / "r.txt"}" & coscribe-hello', env,
        )  # fmt: skip
        out, _ = await proc.communicate()
        output = out.decode("utf-8", errors="replace")
        assert "codexsandbox" in output.lower(), output
        assert "REF-READ" in output, output + _icacls(shelf, reference)
        assert "HELLO-PROGRAM" in output, output + _icacls(program)
        # The deny entries name the sandbox's group, which the person is not in.
        groups = subprocess.run(
            ["whoami", "/groups"], capture_output=True, text=True, check=False
        ).stdout
        assert "codexsandboxusers" not in groups.lower(), groups
        assert (reference / "r.txt").read_text() == "REF-READ"
    finally:
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(shelf, ignore_errors=True)
        shutil.rmtree(program, ignore_errors=True)


@real
async def test_the_unelevated_sandbox_needs_no_administrator_and_holds_writes(
    tmp_path: Path,
) -> None:
    """The mode a person without an administrator picks: no `codex sandbox setup`, and a
    command still writes only its workspace. Its network is held only by its environment, so
    this prints what a connection did rather than asserting it."""
    state = tmp_path / "state"
    # The built-in sandbox where the job built it (#607), else the one that comes with Codex.
    codex = bundled_sandbox() or ensure_codex(state)
    record_sandbox_setup(state, codex, mode="unelevated")
    assert warm_up_sandbox(state) == ""
    tools = _tools(tmp_path, state)
    outside = tmp_path / "outside"
    outside.mkdir()
    made = outside / "made.txt"
    connect = (
        "import tempfile; tempfile.TemporaryFile().close(); print('PY-RAN'); import socket; "
        "socket.create_connection(('1.1.1.1', 443), 5); print('NET-OPEN')"
    )
    command = (
        f'whoami & echo inside> made.txt & echo outside> "{made}" & '
        f'"{sys.executable}" -c "{connect}"'
    )
    started = await tools["RunCommandInBackground"](command=command, description="probe")
    output = str((await _finished(tools, started["task_id"])).get("output", ""))
    print("unelevated sandbox output:", output)
    assert (tmp_path / "workspace" / "made.txt").read_text().strip() == "inside", output
    assert not made.exists(), output
    assert "PY-RAN" in output, output


# Last in the file: it removes the sandbox the tests above share.
@real
async def test_a_command_fails_closed_when_the_sandbox_was_removed_behind_the_apps_back(
    tmp_path: Path, sandboxed_state: Path
) -> None:
    tools = _tools(tmp_path, sandboxed_state)
    codex = sandbox_codex(sandboxed_state)
    assert codex is not None
    home = {**os.environ, "CODEX_HOME": str(sandbox_home(sandboxed_state))}
    removed = subprocess.run(
        sandbox_uninstall_argv(codex), env=home, capture_output=True, text=True, check=False
    )
    assert removed.returncode == 0, removed.stdout + removed.stderr

    started = await tools["RunCommandInBackground"](
        command="whoami & echo inside> made.txt", description="after removal"
    )
    result = await _finished(tools, started["task_id"])

    # Codex either refuses or sets the sandbox up again (the runner is an administrator); never
    # does the command run as the person.
    output = result.get("output", "")
    ran_as = output.splitlines()[0].lower() if output.strip() else ""
    assert os.environ["USERNAME"].lower() not in ran_as, output
    if result["status"] == "succeeded":
        assert "codexsandbox" in ran_as, output
    else:
        assert not (tmp_path / "workspace" / "made.txt").exists(), output


class _StubResponses(http.server.BaseHTTPRequestHandler):
    """A Responses API that has Codex run `commands` one by one with whichever shell tool it
    offers, then reply "done"; what came back from each is kept in `outputs`."""

    commands: list[str] = []
    outputs: list[str] = []
    tools: list[str] = []

    def log_message(self, *args: Any) -> None:
        pass

    def do_GET(self) -> None:
        self._send(200, "application/json", b'{"object": "list", "data": []}')

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"{}")
        offered = [str(t.get("name") or t.get("type")) for t in body.get("tools") or []]
        type(self).tools = offered
        done = [i for i in body.get("input") or [] if i.get("type") == "function_call_output"]
        type(self).outputs = [str(i.get("output")) for i in done]
        rid = f"resp-{len(done)}"
        args: dict[str, Any]
        item: dict[str, Any]
        if len(done) < len(self.commands):
            command = self.commands[len(done)]
            escalate = command.startswith("ESCALATE ")
            command = command.removeprefix("ESCALATE ")
            if "shell_command" in offered:
                name, args = "shell_command", {"command": command}
            elif "exec_command" in offered:
                name, args = "exec_command", {"cmd": command}
            else:
                name, args = (
                    "shell",
                    {"command": ["powershell.exe", "-NoProfile", "-Command", command]},
                )
            if escalate:
                args |= {"sandbox_permissions": "require_escalated", "justification": "needed"}
            item = {"type": "function_call", "call_id": f"call-{len(done)}", "name": name,
                    "arguments": json.dumps(args)}  # fmt: skip
        else:
            item = {"type": "message", "role": "assistant", "id": "m1",
                    "content": [{"type": "output_text", "text": "done"}]}  # fmt: skip
        usage = {"input_tokens": 1, "input_tokens_details": None, "output_tokens": 1,
                 "output_tokens_details": None, "total_tokens": 2}  # fmt: skip
        events = [
            {"type": "response.created", "response": {"id": rid}},
            {"type": "response.output_item.done", "item": item},
            {"type": "response.completed", "response": {"id": rid, "usage": usage}},
        ]
        sse = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        self._send(200, "text/event-stream", sse.encode())

    def _send(self, status: int, kind: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@real
async def test_the_code_modules_commands_run_in_the_sandbox_and_stay_in_it(
    tmp_path: Path, sandboxed_state: Path
) -> None:
    # Issue #616: Codex's own commands, run by the code module's real app-server against a stub
    # model, write the task's folder and nothing outside it, and a refused one is not run outside
    # the sandbox.
    # In Documents, which is hidden, as a person's project would be: PowerShell still starts in
    # it, since only what is beside the way down is denied.
    base = Path(os.environ["USERPROFILE"]) / "Documents" / f"coscribe-{uuid.uuid4().hex}"
    work, outside = base / "work", base / "outside"
    work.mkdir(parents=True)
    outside.mkdir()
    Capabilities(sandboxed_state).set("commands", True)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _StubResponses)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _StubResponses.commands = [
        "'WHERE:' + (Get-Location).Path",
        "Set-Content -Path inside.txt -Value in",
        f"Set-Content -Path '{outside / 'x.txt'}' -Value out",
        # A request to run outside the sandbox: approved, Codex would make the whole disk
        # writable, so it runs where it never asks and refuses this.
        f"ESCALATE Set-Content -Path '{outside / 'y.txt'}' -Value out",
        "whoami",
    ]
    providers = {"stub": {"base_url": f"http://127.0.0.1:{server.server_port}/v1", "api_key": "x"}}
    spec = launch_spec(ensure_codex(sandboxed_state), sandboxed_state, providers, None)
    spec = dataclasses.replace(
        spec, env={**spec.env, "RUST_LOG": "codex_windows_sandbox=debug,codex_core=debug"}
    )
    host = CodexHost(lambda: spec)
    asked: list[ApprovalRequest] = []

    async def approve(request: ApprovalRequest) -> bool:
        asked.append(request)
        return True

    try:
        sandbox = code_command_profile(sandboxed_state, "t1", work, [])
        assert sandbox is not None
        profile, env = sandbox
        thread = CodexThread(
            host, codex_model("stub:stub-model", providers), work, env=env, permissions=profile
        )
        result = await asyncio.wait_for(thread.run_turn("go", approve), 300)
    except TimeoutError:
        result = None
    finally:
        await host.shutdown(force=True)
        server.shutdown()

    logs = [spec.log_path, *spec.home.rglob("*.log")]
    log = "\n".join(f"== {p}\n{p.read_text(errors='replace')[-6000:]}" for p in logs if p.is_file())
    context = (
        f"tools {_StubResponses.tools}, outputs {_StubResponses.outputs}, asked {asked}, "
        f"profile {profile}, config {(spec.home / 'config.toml').read_text()}, log {log}"
    )
    try:
        assert result is not None, f"the turn didn't end: {context}"
        assert result.status == "completed", (result.error, context)
        assert f"WHERE:{work}".lower() in _StubResponses.outputs[0].lower(), context
        assert (work / "inside.txt").exists(), context
        assert (work / "inside.txt").read_text(encoding="utf-8-sig").strip() == "in", context
        assert not (outside / "x.txt").exists(), context
        assert not (outside / "y.txt").exists(), context
        assert "codexsandbox" in _StubResponses.outputs[-1].lower(), context
        # Nothing is asked in the sandbox, and Codex itself refuses the request to leave it.
        assert asked == [], context
        assert "reject command" in _StubResponses.outputs[3], context
    finally:
        shutil.rmtree(base, ignore_errors=True)


@real
def test_coscribes_own_libreoffice_is_downloaded_unpacked_and_converts_each_format() -> None:
    """The whole of decision 0026's download: the pinned MSI, `msiexec /a`, the trim, and a copy
    that still turns Word, Excel and PowerPoint files into PDF. The runner is an administrator, so
    that it needs none is checked by hand (log/2026-10-27-libreoffice-download.md)."""
    # A short folder: LibreOffice's own files nest deeply, and under pytest's long temporary path
    # the conversion made no PDF; a path past Windows' 260 characters is the suspect.
    tmp_path = Path(os.environ.get("SystemDrive", "C:") + "\\lot")
    shutil.rmtree(tmp_path, ignore_errors=True)
    tmp_path.mkdir()
    try:
        assert _libreoffice_in(tmp_path) == ["a.pdf", "b.pdf", "c.pdf"]
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


def _libreoffice_in(tmp_path: Path) -> list[str]:
    from docx import Document
    from openpyxl import Workbook
    from pptx import Presentation

    from coscribe.tools import find_libreoffice, libreoffice_status
    from coscribe.tools.libreoffice import convert_to_pdf
    from coscribe.tools.libreoffice_install import install_libreoffice, remove_libreoffice

    launcher = install_libreoffice(tmp_path)
    assert find_libreoffice(tmp_path) == (launcher, "own")
    status = libreoffice_status(tmp_path)
    assert status["version"] is not None and status["version"].startswith("26.8")
    size = sum(f.stat().st_size for f in launcher.parents[1].rglob("*") if f.is_file())
    assert size < 700 * 1024 * 1024, size

    word = tmp_path / "a.docx"
    document = Document()
    document.add_paragraph("Word")
    document.save(str(word))
    sheet = tmp_path / "b.xlsx"
    workbook = Workbook()
    workbook.active["A1"] = "Excel"
    workbook.save(sheet)
    deck = tmp_path / "c.pptx"
    presentation = Presentation()
    presentation.slides.add_slide(presentation.slide_layouts[0]).shapes.title.text = "PowerPoint"
    presentation.save(str(deck))
    made = []
    for source in (word, sheet, deck):
        pdf = convert_to_pdf(launcher, source, tmp_path / "pdf", tmp_path / "profile", timeout=180)
        assert pdf.read_bytes().startswith(b"%PDF"), source.name
        made.append(pdf.name)

    remove_libreoffice(tmp_path)
    assert find_libreoffice(tmp_path) is None
    return made


@real
def test_edge_draws_a_page_and_reports_its_overlapping_text() -> None:
    from coscribe.conversation.page_shot import find_browser, shoot_page

    browser = find_browser()
    assert browser and browser.lower().endswith(("msedge.exe", "chrome.exe")), browser
    page = (
        b"<html><head><style>body{margin:0}p{position:absolute;top:10px;left:10px;font:30px Arial}"
        b"</style></head><body><p>Title text</p><p>Over it</p></body></html>"
    )
    shot = shoot_page(page, 400, 300, fixed=True)

    assert shot.png.startswith(b"\x89PNG")
    assert shot.report["text_overlapping"] == [["Title text", "Over it"]]


@pytest.fixture(scope="session")
def patch_codex_state(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("patch-codex")


@pytest.fixture(scope="session")
def patch_codex(patch_codex_state: Path) -> Path:
    return ensure_codex(patch_codex_state)


@real
@pytest.mark.parametrize(
    "syntax,allowed,content",
    [
        ("quoted", False, "BEFORE\n"),
        ("heredoc", False, "BEFORE\n"),
        ("heredoc", True, "AFTER\n"),
    ],
)
async def test_code_patch_submission_reaches_file_approval_without_enabling_commands(
    tmp_path: Path, patch_codex: Path, syntax: str, allowed: bool, content: str
) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("BEFORE\n", encoding="utf-8")
    patch = "*** Begin Patch\n*** Update File: notes.txt\n@@\n-BEFORE\n+AFTER\n*** End Patch"
    command = (
        f'apply_patch "{patch}"' if syntax == "quoted" else f"apply_patch <<'PATCH'\n{patch}\nPATCH"
    )
    _StubResponses.commands, _StubResponses.outputs = [command], []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _StubResponses)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    providers = {"stub": {"base_url": f"http://127.0.0.1:{server.server_port}/v1", "api_key": "x"}}
    spec = launch_spec(patch_codex, tmp_path / "state", providers, None)
    host = CodexHost(lambda: spec)
    asked: list[ApprovalRequest] = []

    async def decide(request: ApprovalRequest) -> bool:
        asked.append(request)
        return allowed

    try:
        thread = CodexThread(host, codex_model("stub:unknown-patch-model", providers), tmp_path)
        result = await asyncio.wait_for(thread.run_turn("Change BEFORE to AFTER.", decide), 60)
    finally:
        await host.shutdown(force=True)
        server.shutdown()
        server.server_close()

    assert result.status == "completed", result.error
    assert "exec_command" in _StubResponses.tools
    assert "apply_patch" not in _StubResponses.tools
    assert target.read_text(encoding="utf-8") == content
    if syntax == "quoted":
        assert asked == []
        assert "rejected by user" in str(_StubResponses.outputs)
    else:
        assert [request.kind for request in asked] == ["file_change"]
        assert {Path(path).resolve() for path in asked[0].paths} == {target.resolve()}


@real
async def test_codex_is_not_downloaded_twice_and_stops_once_idle(
    tmp_path: Path, patch_codex_state: Path, patch_codex: Path
) -> None:
    # The fixture downloaded it into an empty folder; an installed one is used as it is, even
    # with nowhere to download from.
    assert ensure_codex(patch_codex_state, wheel_url="http://127.0.0.1:9/none.whl") == patch_codex

    _StubResponses.commands, _StubResponses.outputs = [], []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _StubResponses)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    providers = {"stub": {"base_url": f"http://127.0.0.1:{server.server_port}/v1", "api_key": "x"}}
    spec = launch_spec(patch_codex, tmp_path / "state", providers, None)
    host = CodexHost(lambda: spec, idle_seconds=1.0)
    try:
        thread = CodexThread(host, codex_model("stub:unknown-idle-model", providers), tmp_path)
        result = await asyncio.wait_for(thread.run_turn("Say done.", _never), 60)
        assert result.status == "completed", result.error
        app_server = host.server
        assert app_server is not None and app_server._process is not None
        pid = app_server._process.pid
        for _ in range(100):
            if host.server is None and not _alive(pid):
                break
            await asyncio.sleep(0.1)
    finally:
        await host.shutdown(force=True)
        server.shutdown()
        server.server_close()

    assert host.server is None, "the app-server was still held after the idle time"
    assert not _alive(pid), "the app-server process kept running after it went idle"


async def _never(request: ApprovalRequest) -> bool:
    return False


@real
def test_locked_overwrite_preserves_both_docs_across_volumes(tmp_path: Path) -> None:
    """A real sharing denial after companion publication, then the same authorized move."""
    from tempfile import TemporaryDirectory

    from coscribe.tools.files import FileToolkit

    from .test_file_move import _doc, _snapshot

    with TemporaryDirectory(dir=_other_volume(tmp_path)) as destination:
        folder = Path(destination).resolve()
        source = tmp_path / "report.md"
        target = folder / source.name
        _doc(source, "new report")
        _doc(target, "previous report")
        assert source.stat().st_dev != target.stat().st_dev
        before, previous = _snapshot(tmp_path), _snapshot(folder)
        files = FileToolkit(tmp_path, extra_writable=[folder])
        with target.open("rb"), pytest.raises(PermissionError) as denied:
            files.move_file(source.name, str(target), overwrite=True)
        assert denied.value.winerror in (5, 32)
        assert Path(denied.value.filename) == target
        assert _snapshot(tmp_path) == before
        assert _snapshot(folder) == previous

        files.move_file(source.name, str(target), overwrite=True)
        assert not _snapshot(tmp_path)
        assert _snapshot(folder) == before


def _other_volume(tmp_path: Path) -> Path:
    # The hosted runner keeps the checkout and the user profile on different volumes.
    candidates = [Path.cwd(), Path.home(), Path(os.environ["LOCALAPPDATA"])]
    other = next((p for p in candidates if p.stat().st_dev != tmp_path.stat().st_dev), None)
    assert other is not None, "Windows move check requires two distinct writable volumes"
    return other


@real
def test_a_cross_volume_move_stopped_after_publication_keeps_both_docs(tmp_path: Path) -> None:
    from tempfile import TemporaryDirectory

    from .test_file_move import _check_stopped_move

    with TemporaryDirectory(dir=_other_volume(tmp_path)) as destination:
        folder = Path(destination).resolve()
        assert tmp_path.stat().st_dev != folder.stat().st_dev
        _check_stopped_move(tmp_path, folder)
        assert not list(folder.glob(".coscribe-move-*"))


def _short_name(path: Path) -> Path:
    import ctypes

    short = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetShortPathNameW(str(path), short, len(short))
    assert 0 < length < len(short)
    return path.with_name(Path(short.value).name)


@real
@pytest.mark.parametrize("kind", ["case", "short", "junction"])
def test_two_processes_reserve_one_doc_through_aliases(tmp_path: Path, kind: str) -> None:
    from tempfile import TemporaryDirectory

    from .test_doc_files import _assert_one_save

    # Short names can be disabled per volume. Try the system volume as well,
    # never change the runner's 8.3 settings or silently use the long name.
    for root in (tmp_path, Path.home()):
        with TemporaryDirectory(dir=root) as work:
            folder = Path(work) / "reports"
            folder.mkdir()
            path = folder / "Quarterly planning notes.md"
            path.write_bytes(b"---\ncoscribe: doc\n---\n\nFirst.\n")
            if kind == "short":
                alias = _short_name(path)
                if alias == path:
                    continue
            elif kind == "case":
                alias = path.with_name(path.name.swapcase())
            else:
                link = Path(work) / "also-reports"
                subprocess.run(["cmd", "/d", "/c", "mklink", "/J", link, folder], check=True)
                alias = link / path.name
            _assert_one_save(path, alias)
            return
    pytest.fail("No real 8.3 alias on either Windows volume")


def _trial_folder(folder: Path) -> None:
    from . import windows_save_trial as trial

    folder.mkdir()
    trial.require_ntfs(folder)
    trial.record(folder / "trial-marker", b"synthetic")
    trial.record(folder / "file", trial.ORIGINAL)
    trial.explicit_permissions(folder / "file")
    for label in ("swap", "repair-call"):
        trial.record(folder / label, bytes(16))


def _trial_process(
    folder: Path,
    *,
    saves: dict[str, bytes] | None = None,
    in_place: bool = False,
    stop: str = "",
    delay: float | None = None,
    restart: bool = False,
    steps: bool = False,
) -> str:
    # The pytest process is the independent writer. Only the disposable child
    # running the replacement trial can be interrupted here.
    from . import windows_save_trial as trial

    command = [
        sys.executable,
        "-I",
        str(Path(trial.__file__).resolve()),
        "restart" if restart else ("steps" if steps else "save"),
    ]
    with subprocess.Popen(
        command,
        cwd=folder,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    ) as child:
        assert child.stdin and child.stdout
        pending = dict(saves or {})
        try:
            for line in child.stdout:
                step = line.strip()
                if step in pending:
                    data = pending.pop(step)
                    if in_place:
                        (folder / "file").write_bytes(data)
                    else:
                        other = folder / "outside"
                        trial.record(other, data)
                        trial.explicit_permissions(other)
                        other.replace(folder / "file")
                if step == stop:
                    if delay is not None:
                        child.stdin.write("continue\n")
                        child.stdin.flush()
                        deadline = time.perf_counter() + delay
                        while time.perf_counter() < deadline:
                            pass
                    child.kill()
                    assert child.wait(timeout=10) != 0
                    assert not pending
                    return "interrupted"
                child.stdin.write("continue\n")
                child.stdin.flush()
            assert child.wait(timeout=10) == 0
            assert not pending and not stop
            return (folder / "result").read_text(encoding="utf-8")
        finally:
            if child.poll() is None:
                child.kill()


@real
@pytest.mark.parametrize("in_place", [False, True])
@pytest.mark.parametrize("step", ["copied", "prepared", "published", "read-back"])
def test_ntfs_trial_external_save(tmp_path: Path, step: str, in_place: bool) -> None:
    from . import windows_save_trial as trial

    folder = tmp_path / "external"
    _trial_folder(folder)
    result = _trial_process(folder, saves={step: trial.OUTSIDE}, in_place=in_place)
    assert result == {"copied": "changed", "prepared": "conflict"}.get(step, "uncertain")
    assert (folder / "file").read_bytes() == trial.OUTSIDE
    assert (folder / "before").read_bytes() == trial.ORIGINAL
    if step == "prepared":
        assert (folder / "displaced").read_bytes() == trial.OUTSIDE
        assert (folder / "during-repair").read_bytes() == trial.EDIT


@real
def test_ntfs_trial_native_failures(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from contextlib import ExitStack

    from . import windows_save_trial as trial

    observed = set()
    for case in ("open-target", "open-edit", "missing-edit", "missing-directory"):
        folder = tmp_path / case
        _trial_folder(folder)
        target = folder / "file"
        edit = folder / "edit"
        if case != "missing-edit":
            trial.record(edit, trial.EDIT)
            trial.explicit_permissions(edit)
        backup = (folder / "missing" if case == "missing-directory" else folder) / "displaced"
        trial.record(folder / "prepared", str(backup.relative_to(folder)).encode())
        acl = trial.permissions(target)
        with ExitStack() as held:
            if case.startswith("open-"):
                held.enter_context((target if case == "open-target" else edit).open("rb"))
            error = trial.replace(target, edit, backup)
        assert error
        observed.add(error)
        # Record the real native outcome before any repair. The hashes refer
        # only to known disposable inputs. Unexpected states fail the trial.
        state = {
            path.name: (path.read_bytes(), trial.permissions(path))
            for path in (target, edit, backup)
            if path.exists()
        }
        with capsys.disabled():
            print(
                "NTFS trial",
                case,
                error,
                sorted(state),
                "missing before repair",
                not target.exists(),
            )
        trial.restore_name(folder, backup)
        assert target.read_bytes() == trial.ORIGINAL
        assert trial.permissions(target) == acl
        assert all(mode == acl for _, mode in state.values())
        assert all(
            value == (trial.EDIT if name == "edit" else trial.ORIGINAL)
            for name, (value, _) in state.items()
        )
        if case != "missing-edit":
            assert edit.read_bytes() == trial.EDIT
        if error == 1177:
            assert "displaced" in state and "file" not in state
        elif error in (1175, 1176):
            assert "file" in state and "edit" in state
    with capsys.disabled():
        print("NTFS trial only. Unverified native failures:", sorted({1175, 1176, 1177} - observed))


@real
def test_ntfs_trial_interruption(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import random

    from . import windows_save_trial as trial

    clean = tmp_path / "clean"
    _trial_folder(clean)
    original_acl = trial.permissions(clean / "file")
    assert _trial_process(clean) == "confirmed"
    assert (clean / "file").read_bytes() == trial.EDIT
    assert (clean / "displaced").read_bytes() == trial.ORIGINAL

    elapsed = trial.duration(clean, "swap")
    assert (
        trial.permissions(clean / "file") == trial.permissions(clean / "displaced") == original_acl
    )
    rng = random.Random(2078)
    cases: list[tuple[str, float | None]] = [
        (step, None) for step in ("copied", "prepared", "published", "read-back")
    ]
    cases.extend(("swap", elapsed * rng.uniform(0, limit)) for limit in (1, 4) for _ in range(32))
    counts = {"before": 0, "bracketed": 0, "after": 0}
    missing = 0
    caught = 0
    for index, (step, delay) in enumerate(cases):
        folder = tmp_path / str(index)
        _trial_folder(folder)
        assert _trial_process(folder, stop=step, delay=delay) == "interrupted"
        missing += int(not (folder / "file").exists())
        caught += int(delay is not None and (folder / "displaced").exists())
        if delay is not None:
            counts[trial.interval(folder, "swap")] += 1
        result = _trial_process(folder, restart=True)
        assert trial.permissions(folder / "file") == trial.permissions(clean / "file")
        if result == "confirmed":
            assert (folder / "file").read_bytes() == trial.EDIT
            assert (folder / "displaced").read_bytes() == trial.ORIGINAL
        else:
            assert result in ("unfinished", "uncertain")
            assert (folder / "file").read_bytes() == trial.ORIGINAL
        assert (folder / "before").read_bytes() == trial.ORIGINAL
    with capsys.disabled():
        print("NTFS trial seconds, random stops relative to call markers:", elapsed, counts)
        print("NTFS trial random stops with backup present:", caught, "of 64")
        print("NTFS trial names missing before restart:", missing, "of", len(cases))
    assert counts["after"] > 0, "inconclusive timing: no post-call random stops"


@real
@pytest.mark.parametrize(
    ("late", "stop"),
    [
        (late, stop)
        for late in ("repair-ready", "repair-call")
        for stop in ("", "published", "repair-ready")
    ]
    + [("repair-call", "repaired"), ("repair-ready", "repair-call")],
)
@pytest.mark.parametrize("in_place", [True, False])
def test_ntfs_trial_two_saves(tmp_path: Path, stop: str, in_place: bool, late: str) -> None:
    from . import windows_save_trial as trial

    folder = tmp_path / "two"
    _trial_folder(folder)
    original_acl = trial.permissions(folder / "file")
    first = {"prepared": trial.OUTSIDE}
    second = {late: trial.SECOND}
    between = stop in ("published", "repair-ready", "repair-call")
    result = _trial_process(
        folder, saves=first if between else first | second, in_place=in_place, stop=stop
    )
    if stop:
        assert result == "interrupted"
        result = _trial_process(
            folder, saves=second if between else {}, in_place=in_place, restart=True
        )
    assert (folder / "before").read_bytes() == trial.ORIGINAL
    assert (folder / "displaced").read_bytes() == trial.OUTSIDE
    assert trial.permissions(folder / "file") == original_acl
    if late == "repair-ready":
        assert result == "conflict"
        assert (folder / "file").read_bytes() == trial.SECOND
    else:
        assert result == "conflict: later outside save in during-repair"
        assert (folder / "file").read_bytes() == trial.OUTSIDE
        assert (folder / "during-repair").read_bytes() == trial.SECOND


@real
@pytest.mark.parametrize("stop", ["", "held", "aside", "installed"])
def test_ntfs_trial_two_steps(tmp_path: Path, stop: str) -> None:
    from . import windows_save_trial as trial

    folder = tmp_path / "steps"
    _trial_folder(folder)
    target = folder / "file"
    acl = trial.permissions(target)
    result = _trial_process(folder, steps=True, stop=stop)
    if stop:
        assert result == "interrupted"
        assert target.exists() == (stop != "aside")
        result = _trial_process(folder, restart=True)
        assert (
            result == {"installed": "confirmed", "held": "unfinished", "aside": "uncertain"}[stop]
        )
    else:
        assert result == "observed"
    assert target.read_bytes() == (trial.ORIGINAL if stop in ("held", "aside") else trial.EDIT)
    assert trial.permissions(target) == acl
    if stop != "held":
        assert (folder / "displaced").read_bytes() == trial.ORIGINAL


@real
@pytest.mark.parametrize("stop", ["", "aside"])
def test_ntfs_trial_gap_filled(tmp_path: Path, stop: str) -> None:
    from . import windows_save_trial as trial

    folder = tmp_path / "filled"
    _trial_folder(folder)
    result = _trial_process(folder, steps=True, saves={"aside": trial.OUTSIDE}, stop=stop)
    if stop:
        assert result == "interrupted"
        assert _trial_process(folder, restart=True) == "uncertain"
    else:
        assert result == "conflict"
    assert (folder / "file").read_bytes() == trial.OUTSIDE
    assert (folder / "displaced").read_bytes() == trial.ORIGINAL
    assert (folder / "edit").read_bytes() == trial.EDIT


@real
def test_ntfs_trial_repair_interruption(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import random

    from . import windows_save_trial as trial

    clean = tmp_path / "calibrate"
    _trial_folder(clean)
    assert _trial_process(clean, saves={"prepared": trial.OUTSIDE}) == "conflict"
    elapsed = trial.duration(clean, "repair-call")
    rng = random.Random(2188)
    counts = {"before": 0, "bracketed": 0, "after": 0}
    missing = 0
    for index in range(32):
        folder = tmp_path / str(index)
        _trial_folder(folder)
        result = _trial_process(
            folder,
            saves={"prepared": trial.OUTSIDE, "repair-call": trial.SECOND},
            stop="repair-call",
            delay=elapsed * rng.uniform(0, 1 if index < 16 else 4),
        )
        assert result == "interrupted"
        counts[trial.interval(folder, "repair-call")] += 1
        missing += int(not (folder / "file").exists())
        result = _trial_process(folder, restart=True)
        assert (folder / "displaced").read_bytes() == trial.OUTSIDE
        assert trial.permissions(folder / "file") == trial.permissions(clean / "file")
        if (folder / "file").read_bytes() != trial.SECOND:
            assert result == "conflict: later outside save in during-repair"
            assert (folder / "during-repair").read_bytes() == trial.SECOND
    with capsys.disabled():
        print(
            "NTFS trial repair seconds, stops relative to markers, names missing:",
            elapsed,
            counts,
            missing,
        )
    assert counts["after"] > 0, "inconclusive timing: no post-repair random stops"
