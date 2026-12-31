"""The code module's Codex adapter, against tests/fake_codex_app_server.py."""

from __future__ import annotations

import asyncio
import json
import os
import shlex
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

from coscribe.code_runtime import client as client_module
from coscribe.code_runtime import launch as launch_module
from coscribe.code_runtime.client import AppServerError
from coscribe.code_runtime.install import CodexUnavailable, codex_path_dir
from coscribe.code_runtime.launch import (
    DISABLED_FEATURES,
    CodexHost,
    CodexModel,
    LaunchSpec,
    codex_model,
    config_toml,
    launch_spec,
)
from coscribe.code_runtime.thread import (
    ApprovalRequest,
    CodexEvent,
    CodexThread,
    _Turn,
    changed_files,
    reads_only,
    shell_script,
)

FAKE = Path(__file__).with_name("fake_codex_app_server.py")
MODEL = CodexModel("coscribe_deepseek", "deepseek-flash")


def _spec(tmp_path: Path, config: str = "") -> LaunchSpec:
    home = tmp_path / "home"
    env = {
        **os.environ,
        "CODEX_HOME": str(home),
        "FAKE_CODEX_LOG": str(tmp_path / "requests.jsonl"),
    }
    return LaunchSpec(
        argv=(sys.executable, str(FAKE)),
        env=env,
        config=config,
        home=home,
        log_path=tmp_path / "app-server.log",
    )


def _requests(tmp_path: Path) -> list[dict[str, Any]]:
    path = tmp_path / "requests.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


async def _wait_for_request(tmp_path: Path, method: str, timeout: float = 20.0) -> None:
    # A fixed sleep raced a slow Windows runner: the turn was cancelled before turn/start was sent,
    # so there was nothing to interrupt.
    log = tmp_path / "requests.jsonl"
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if log.exists() and method in [r.get("method") for r in _requests(tmp_path)]:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"Codex was never sent {method}")


def _thread(host: CodexHost, workdir: Path, **options: Any) -> CodexThread:
    # Short enough that a turn which never ends fails the test instead of
    # hanging it.
    options.setdefault("stall_seconds", 10.0)
    return CodexThread(host, MODEL, workdir, **options)


@pytest.fixture
def workdir(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


@pytest.fixture
async def host(tmp_path: Path) -> Any:
    codex = CodexHost(lambda: _spec(tmp_path))
    yield codex
    await codex.shutdown(force=True)


class _Approvals:
    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.seen: list[ApprovalRequest] = []

    async def __call__(self, request: ApprovalRequest) -> bool:
        self.seen.append(request)
        return self.answer


async def test_a_turn_streams_text_and_reports_usage(
    host: CodexHost, workdir: Path, tmp_path: Path
) -> None:
    thread = _thread(host, workdir)
    events: list[CodexEvent] = []

    async def on_event(event: CodexEvent) -> None:
        events.append(event)

    result = await thread.run_turn("basic", _Approvals(True), on_event)

    assert result.status == "completed"
    assert result.text == "Hello from Codex"
    assert "".join(e.data["text"] for e in events if e.kind == "text") == "Hello from Codex"
    assert (result.usage.input_tokens, result.usage.cached_input_tokens) == (1000, 800)
    assert result.usage.output_tokens == 200
    assert result.files_changed == []
    assert thread.thread_id is not None
    saved = json.loads((tmp_path / "home" / "fake_threads.json").read_text(encoding="utf-8"))
    assert thread.thread_id in saved


async def test_events_reach_a_slow_watcher_in_order_and_before_the_turn_ends(
    host: CodexHost, workdir: Path
) -> None:
    events: list[CodexEvent] = []

    async def slow_on_first(event: CodexEvent) -> None:
        if not events:
            await asyncio.sleep(0.2)
        events.append(event)

    await _thread(host, workdir).run_turn("basic", _Approvals(True), slow_on_first)

    assert [e.kind for e in events] == ["text", "text", "message", "usage"]
    assert "".join(e.data["text"] for e in events if e.kind == "text") == "Hello from Codex"


async def test_a_codex_that_never_starts_is_an_error_not_a_hang(
    tmp_path: Path, workdir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(client_module, "_START_SECONDS", 0.5)

    def spec() -> LaunchSpec:
        base = _spec(tmp_path)
        return LaunchSpec(
            base.argv, {**base.env, "FAKE_CODEX_NO_INIT": "1"}, "", base.home, base.log_path
        )

    codex = CodexHost(spec)
    try:
        with pytest.raises(AppServerError, match="didn't start"):
            await asyncio.wait_for(_thread(codex, workdir).run_turn("basic", _Approvals(True)), 20)
    finally:
        await codex.shutdown(force=True)


async def test_the_thread_runs_unsandboxed_with_every_action_coming_back(
    host: CodexHost, workdir: Path, tmp_path: Path
) -> None:
    thread = _thread(
        host, workdir, developer_instructions="Reply in Chinese.", context_window=1048576
    )
    await thread.run_turn("basic", _Approvals(True))

    sent = {r["method"]: r["params"] for r in _requests(tmp_path) if "method" in r}
    assert sent["initialize"]["capabilities"] == {"experimentalApi": True}
    started = sent["thread/start"]
    assert started["approvalPolicy"] == "untrusted"
    assert started["sandbox"] == "danger-full-access"
    assert (started["model"], started["modelProvider"]) == ("deepseek-flash", "coscribe_deepseek")
    assert started["cwd"] == str(workdir)
    assert started["developerInstructions"] == "Reply in Chinese."
    assert started["config"] == {"model_context_window": 1048576}


async def test_a_resumed_thread_gets_the_current_patch_instructions(
    host: CodexHost, workdir: Path, tmp_path: Path
) -> None:
    first = _thread(host, workdir, developer_instructions="old instructions")
    await first.run_turn("basic", _Approvals(True))
    resumed = _thread(
        host,
        workdir,
        thread_id=first.thread_id,
        developer_instructions="updated patch instructions",
    )
    await resumed.run_turn("basic", _Approvals(True))
    params = next(r["params"] for r in _requests(tmp_path) if r.get("method") == "thread/resume")
    assert resumed.resumed
    assert params["developerInstructions"] == "updated patch instructions"
    assert params["approvalPolicy"] == "untrusted"


async def test_a_command_is_refused_without_asking(host: CodexHost, workdir: Path) -> None:
    approvals = _Approvals(True)
    events: list[CodexEvent] = []

    async def on_event(event: CodexEvent) -> None:
        events.append(event)

    result = await _thread(host, workdir).run_turn("approve", approvals, on_event)

    assert approvals.seen == []
    assert result.text == "was declined"
    assert not (workdir / "made.txt").exists()
    assert result.files_changed == []
    assert [e.data["command"] for e in events if e.kind == "command_refused"] == [
        "/bin/bash -lc 'echo made > made.txt'"
    ]


async def test_in_the_sandbox_the_thread_runs_under_its_profile(
    host: CodexHost, workdir: Path, tmp_path: Path
) -> None:
    await _thread(host, workdir, permissions="coscribe-abc").run_turn("basic", _Approvals(True))

    sent = {r["method"]: r["params"] for r in _requests(tmp_path) if "method" in r}
    started = sent["thread/start"]
    assert started["permissions"] == "coscribe-abc"
    assert "sandbox" not in started
    assert started["approvalPolicy"] == "never"


async def test_in_the_sandbox_commands_and_file_changes_run_without_asking(
    host: CodexHost, workdir: Path
) -> None:
    approvals = _Approvals(False)

    for scenario in ("approve", "file"):
        await _thread(host, workdir, permissions="coscribe-abc").run_turn(scenario, approvals)

    assert approvals.seen == []
    assert (workdir / "made.txt").exists() and (workdir / "notes.md").exists()


async def test_in_the_sandbox_whatever_codex_still_asks_is_declined_unasked(
    host: CodexHost, workdir: Path
) -> None:
    # Codex asks nothing under "never"; an ask would be the request to leave the sandbox.
    approvals = _Approvals(True)
    events: list[CodexEvent] = []

    async def on_event(event: CodexEvent) -> None:
        events.append(event)

    result = await _thread(host, workdir, permissions="coscribe-abc").run_turn(
        "insist", approvals, on_event
    )

    assert approvals.seen == []
    assert result.text == "was declined"
    assert not (workdir / "made.txt").exists()
    assert [e.kind for e in events if e.kind == "command_refused"] == ["command_refused"]


async def test_a_declined_command_does_not_run(host: CodexHost, workdir: Path) -> None:
    result = await _thread(host, workdir).run_turn("approve", _Approvals(False))

    assert result.text == "was declined"
    assert not (workdir / "made.txt").exists()
    assert result.files_changed == []


async def test_a_read_inside_the_folder_runs_without_asking(host: CodexHost, workdir: Path) -> None:
    approvals = _Approvals(False)
    events: list[CodexEvent] = []

    async def on_event(event: CodexEvent) -> None:
        events.append(event)

    result = await _thread(host, workdir).run_turn("read", approvals, on_event)

    assert approvals.seen == []
    assert result.text == "ran it"
    assert [e.data["command"] for e in events if e.kind == "auto_approved"] == [
        "/bin/bash -lc 'ls -la'"
    ]


async def test_a_read_outside_the_folder_is_refused(host: CodexHost, workdir: Path) -> None:
    approvals = _Approvals(True)

    result = await _thread(host, workdir).run_turn("readout", approvals)

    assert approvals.seen == []
    assert result.text == "was declined"


@pytest.mark.parametrize(
    "script",
    [
        "ls -la",
        "cat summary.csv",
        "head -n 3 sub/a.csv",
        "grep -rn 华北 .",
        "rg 华北",
        "find . -name x.csv",
        "wc -l summary.csv",
        "cat 'my file.csv'",
        "du -sh sub",
    ],
)
def test_plain_reads_of_the_folder_pass(script: str, tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()

    assert reads_only(f"/bin/bash -lc {shlex.quote(script)}", str(tmp_path), tmp_path)


@pytest.mark.parametrize(
    "script",
    [
        # Taken for reads by Codex's own commandActions, live.
        "cat summary.csv | tee copy.csv",
        "find . -name '*.csv' -delete",
        "find . -exec rm {} +",
        "cat summary.csv > copy.csv",
        "head -n 1 summary.csv; rm -f summary.csv",
        "sed -i s/a/b/ summary.csv",
        "python -c 'print(1)'",
        "cat ../../etc/hostname",
        "ls ..",
        "cat /etc/passwd",
        "cat ~/.ssh/id_rsa",
        "cat $HOME/.netrc",
        "cat .*/secret",
        "rg --pre=sh x .",
        "grep -f ../patterns x .",
        "./cat x",
        "file -C -m magic",
        "cat x && rm x",
        "cat `whoami`",
    ],
)
def test_anything_else_is_asked_about(script: str, tmp_path: Path) -> None:
    assert not reads_only(f"/bin/bash -lc {shlex.quote(script)}", str(tmp_path), tmp_path)


@pytest.mark.skipif(sys.platform == "win32", reason="Codex wraps commands in /bin/bash on POSIX")
def test_codex_cd_prefix_into_the_folder_still_counts_as_a_read(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    folder = str(tmp_path)

    def wrapped(script: str) -> str:
        return f"/bin/bash -lc {shlex.quote(script)}"

    assert reads_only(wrapped(f'cd "{tmp_path}" && ls -la'), folder, tmp_path)
    assert reads_only(wrapped(f"cd '{tmp_path}' && cat summary.csv"), folder, tmp_path)
    assert reads_only(wrapped("cd sub && head -n 3 a.csv"), folder, tmp_path)
    for script in [
        "cd .. && ls",
        "cd / && cat etc/passwd",
        "cd ~ && ls",
        "cd $HOME && ls",
        'cd "$HOME" && ls',
        "cd sub && cd .. && cd .. && ls",
        f'cd "{tmp_path}" && rm -f summary.csv',
        f'cd "{tmp_path}" && cat a > b',
        f'cd "{tmp_path}" && python x.py',
        "cd sub* && ls",
        "cd sub && ls ../..",
    ]:
        assert not reads_only(wrapped(script), folder, tmp_path), script


def test_a_read_outside_the_folder_or_from_outside_it_is_asked_about(tmp_path: Path) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    (folder / "link").symlink_to(tmp_path)

    assert not reads_only("/bin/bash -lc 'ls'", str(tmp_path), folder)
    assert not reads_only("/bin/bash -lc 'cat link/secret'", str(folder), folder)
    assert reads_only("powershell.exe -Command Get-ChildItem", str(folder), folder)
    assert not reads_only("powershell.exe -Command Get-ChildItem", str(tmp_path), folder)
    assert not reads_only("powershell.exe -Command Get-Content link/secret", str(folder), folder)


async def test_a_file_change_is_asked_about_too(host: CodexHost, workdir: Path) -> None:
    approvals = _Approvals(True)
    result = await _thread(host, workdir).run_turn("file", approvals)

    assert [r.kind for r in approvals.seen] == ["file_change"]
    assert result.files_changed == ["notes.md"]


async def test_a_request_nobody_handles_gets_an_error_not_silence(
    host: CodexHost, workdir: Path
) -> None:
    result = await _thread(host, workdir).run_turn("tool", _Approvals(True))

    assert result.status == "completed"
    assert result.text == "-32603"


async def test_events_sent_before_turn_start_answers_are_kept(
    host: CodexHost, workdir: Path
) -> None:
    result = await _thread(host, workdir).run_turn("early", _Approvals(True))

    assert result.status == "completed"
    assert result.text == "early bird"
    assert result.usage.input_tokens == 1000


async def test_a_failed_turn_reports_the_final_error_not_a_retried_one(
    host: CodexHost, workdir: Path
) -> None:
    result = await _thread(host, workdir).run_turn("fail", _Approvals(True))

    assert result.status == "failed"
    assert result.error == "model unavailable"


async def test_codex_dying_mid_turn_fails_the_turn_and_the_next_one_restarts_it(
    host: CodexHost, workdir: Path
) -> None:
    thread = _thread(host, workdir)
    crashed = await thread.run_turn("crash", _Approvals(True))

    assert crashed.status == "failed"
    assert "exit code 3" in (crashed.error or "")

    again = await thread.run_turn("basic", _Approvals(True))
    assert again.status == "completed"


async def test_cancelling_a_turn_interrupts_it_in_codex(
    host: CodexHost, workdir: Path, tmp_path: Path
) -> None:
    run = asyncio.create_task(_thread(host, workdir).run_turn("hang", _Approvals(True)))
    await _wait_for_request(tmp_path, "turn/start")
    run.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run

    methods = [r.get("method") for r in _requests(tmp_path)]
    assert "turn/interrupt" in methods


async def test_cancelling_before_turn_start_returns_interrupts_the_recovered_turn(
    host: CodexHost, workdir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reply_held, release_reply = asyncio.Event(), asyncio.Event()
    captured: dict[str, Any] = {}
    original = client_module.AppServer.request

    async def hold_first_turn_reply(
        server: client_module.AppServer, method: str, params: dict[str, Any]
    ) -> dict[str, Any]:
        reply = await original(server, method, params)
        if method == "turn/start" and not captured:
            # The real server has answered; only delivery to run_turn waits.
            captured.update(
                server=server,
                params=params,
                reply=reply,
                subscription=server._listeners[params["threadId"]],
                start=asyncio.current_task(),
            )
            reply_held.set()
            await release_reply.wait()
        return reply

    monkeypatch.setattr(client_module.AppServer, "request", hold_first_turn_reply)
    thread = _thread(host, workdir)
    approvals = _Approvals(True)
    events: list[CodexEvent] = []

    async def on_event(event: CodexEvent) -> None:
        events.append(event)

    run = asyncio.create_task(thread.run_turn("hang", approvals, on_event))
    try:
        await asyncio.wait_for(reply_held.wait(), 20)
        server, params, reply = captured["server"], captured["params"], captured["reply"]
        subscription = captured["subscription"]
        turn = subscription.listener
        assert params["threadId"] == thread.thread_id
        assert params["input"][0]["text"] == "hang"
        assert reply["turn"]["status"] == "inProgress"
        assert not captured["start"].done() and not run.done()
        assert turn.known_id is None and not turn.done.done()

        assert run.cancel()
        release_reply.set()
        with pytest.raises(asyncio.CancelledError):
            await run
    finally:
        release_reply.set()
        if not run.done():
            run.cancel()
        await asyncio.gather(run, return_exceptions=True)

    thread_id, turn_id = params["threadId"], reply["turn"]["id"]
    interrupts = [r["params"] for r in _requests(tmp_path) if r.get("method") == "turn/interrupt"]
    assert interrupts == [{"threadId": thread_id, "turnId": turn_id}]
    assert captured["start"].done() and not captured["start"].cancelled()
    assert turn.done.done() and not turn.done.cancelled()
    completed = turn.done.result()
    assert (completed["id"], completed["status"]) == (turn_id, "interrupted")
    await asyncio.wait_for(subscription.task, 20)
    assert subscription.queue.empty()
    assert not server._pending and not server._listeners and not server._request_tasks
    assert host.server is server and server.running and not host.in_use
    assert not events and not approvals.seen

    again = await thread.run_turn("basic", approvals, on_event)
    assert (again.status, again.text) == ("completed", "Hello from Codex")
    assert [e.kind for e in events] == ["text", "text", "message", "usage"]
    assert not approvals.seen
    sent = _requests(tmp_path)
    starts = [r["params"] for r in sent if r.get("method") == "turn/start"]
    assert [p["threadId"] for p in starts] == [thread_id, thread_id]
    assert [p["input"][0]["text"] for p in starts] == ["hang", "basic"]
    assert [r["params"] for r in sent if r.get("method") == "turn/interrupt"] == interrupts
    assert [r["params"] for r in sent if r.get("method") == "thread/backgroundTerminals/clean"] == [
        {"threadId": thread_id}
    ]
    assert not server._pending and not server._listeners and not server._request_tasks
    assert host.server is server and server.running and not host.in_use


async def test_a_turn_that_goes_silent_is_stopped(
    host: CodexHost, workdir: Path, tmp_path: Path
) -> None:
    thread = CodexThread(host, MODEL, workdir, stall_seconds=0.5)

    result = await asyncio.wait_for(thread.run_turn("hang", _Approvals(True)), 20)

    assert result.status in ("failed", "interrupted")
    assert "sent nothing" in (result.error or "")
    assert "turn/interrupt" in [r.get("method") for r in _requests(tmp_path)]


async def test_failed_command_variants_interrupt_code_and_report_the_first_error(
    host: CodexHost, workdir: Path, tmp_path: Path
) -> None:
    thread = _thread(host, workdir)

    result = await asyncio.wait_for(thread.run_turn("failedreads", _Approvals(True)), 20)

    assert result.status == "failed"
    assert result.commands == 4
    assert result.error and "4 consecutive unsuccessful commands" in result.error
    assert "Could not read the CSV" in result.error
    assert "turn/interrupt" in [request.get("method") for request in _requests(tmp_path)]


async def test_a_long_quiet_command_is_not_taken_for_a_stall(
    host: CodexHost, workdir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    thread = CodexThread(host, MODEL, workdir, stall_seconds=0.5)
    release = tmp_path / "slowcmd-release"
    observed: bool | None = None
    original_stalled = _Turn.stalled

    def observe_stalled(turn: _Turn, seconds: float) -> bool:
        nonlocal observed
        stalled = original_stalled(turn, seconds)
        # Keep the fake quiet until the real idle check observes the full command duration.
        if (
            observed is None
            and "call-slow" in turn._running
            and turn._loop.time() - turn._last_heard >= 1.5
        ):
            observed = stalled
            release.touch()
        return stalled

    monkeypatch.setattr(_Turn, "stalled", observe_stalled)
    try:
        result = await asyncio.wait_for(thread.run_turn("slowcmd", _Approvals(True)), 20)
    finally:
        release.touch()

    assert result.status == "completed"
    assert result.text == "slept"
    assert observed is False


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A killed child of an exited parent may linger as a zombie.
    status = Path(f"/proc/{pid}/status")
    return not (status.exists() and "State:\tZ" in status.read_text(encoding="utf-8"))


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups")
async def test_shutting_down_ends_what_codex_started(host: CodexHost, workdir: Path) -> None:
    run = asyncio.create_task(_thread(host, workdir).run_turn("child", _Approvals(True)))
    pid_file = workdir / "child.pid"
    for _ in range(100):
        if pid_file.exists() and pid_file.read_text():
            break
        await asyncio.sleep(0.05)
    child = int(pid_file.read_text())
    assert _alive(child)

    await host.shutdown(force=True)

    result = await run
    assert result.status == "failed"
    for _ in range(40):
        if not _alive(child):
            break
        await asyncio.sleep(0.05)
    assert not _alive(child)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups")
async def test_a_cancelled_turn_ends_the_commands_it_started(
    host: CodexHost, workdir: Path
) -> None:
    run = asyncio.create_task(_thread(host, workdir).run_turn("child", _Approvals(True)))
    pid_file = workdir / "child.pid"
    for _ in range(100):
        if pid_file.exists() and pid_file.read_text():
            break
        await asyncio.sleep(0.05)
    child = int(pid_file.read_text())

    run.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run

    assert not _alive(child)
    assert host.server is not None and host.server.running


async def test_an_idle_codex_stops_on_its_own(tmp_path: Path, workdir: Path) -> None:
    codex = CodexHost(lambda: _spec(tmp_path), idle_seconds=0.2)
    try:
        await _thread(codex, workdir).run_turn("basic", _Approvals(True))
        assert codex.server is not None
        await asyncio.sleep(0.6)
        assert codex.server is None
    finally:
        await codex.shutdown(force=True)


async def test_a_changed_setup_restarts_codex_once_it_is_free(
    tmp_path: Path, workdir: Path
) -> None:
    config = {"text": "a"}
    codex = CodexHost(lambda: _spec(tmp_path, config["text"]))
    try:
        await _thread(codex, workdir).run_turn("basic", _Approvals(True))
        first = codex.server
        config["text"] = "b"
        await _thread(codex, workdir).run_turn("basic", _Approvals(True))
        assert codex.server is not first
        assert (tmp_path / "home" / "config.toml").read_text() == "b"
    finally:
        await codex.shutdown(force=True)


def test_only_responses_api_providers_map_to_codex() -> None:
    providers = {"deepseek": {"base_url": "https://api.deepseek.com/v1", "api_key": "k"}}

    assert codex_model("deepseek:deepseek-flash", providers) == CodexModel(
        "coscribe_deepseek", "deepseek-flash"
    )
    assert codex_model("openai:gpt-5", providers).provider_id == "coscribe_openai"
    with pytest.raises(CodexUnavailable, match="Responses API"):
        codex_model("anthropic:claude", providers)
    with pytest.raises(CodexUnavailable):
        codex_model("deepseek-flash", providers)


def test_config_turns_off_overlapping_features_and_uses_responses() -> None:
    text = config_toml(
        {"deepseek": {"base_url": "https://api.deepseek.com/v1/", "api_key": "sk-secret"}},
        openai_key=False,
    )

    assert text.startswith('web_search = "disabled"\n')
    assert "[analytics]\nenabled = false" in text
    for feature in DISABLED_FEATURES:
        assert f"\n{feature} = false" in text
    assert "[model_providers.coscribe_deepseek]" in text
    assert 'base_url = "https://api.deepseek.com/v1"' in text
    assert 'env_key = "COSCRIBE_CODEX_KEY_DEEPSEEK"' in text
    assert 'wire_api = "responses"' in text
    assert "coscribe_openai" not in text
    assert 'env_key = "OPENAI_API_KEY"' in config_toml({}, openai_key=True)
    assert "sk-secret" not in text


def test_codex_commands_get_no_keys_and_the_proxy_without_its_password() -> None:
    proxy = "http://alice:hunter2@proxy.example:8080"

    policy = tomllib.loads(
        config_toml({}, openai_key=True, proxies={"HTTPS_PROXY": proxy, "http_proxy": proxy})
    )["shell_environment_policy"]

    # Codex then drops every name holding KEY, SECRET or TOKEN; checked against the real
    # 0.163.0 binary with `codex sandbox -- env`.
    assert policy["ignore_default_excludes"] is False
    assert policy["exclude"] == [
        "COSCRIBE_CODEX_KEY_*",
        "*PASSWORD*",
        "*PASSWD*",
        "*CREDENTIAL*",
        "*HTTP_PROXY",
        "*HTTPS_PROXY",
        "*ALL_PROXY",
    ]
    assert policy["set"] == {
        "HTTPS_PROXY": "http://proxy.example:8080",
        "http_proxy": "http://proxy.example:8080",
    }
    assert "set" not in tomllib.loads(config_toml({}, openai_key=True))["shell_environment_policy"]


def test_the_launch_hands_codex_the_proxy_it_started_with_for_its_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://alice:hunter2@proxy.example:8080")

    spec = launch_spec(tmp_path / "codex", tmp_path, {}, None)

    assert spec.env["HTTPS_PROXY"] == "http://alice:hunter2@proxy.example:8080"
    assert "hunter2" not in spec.config
    assert '"HTTPS_PROXY" = "http://proxy.example:8080"' in spec.config


def test_the_launch_puts_the_script_env_and_rg_first_and_keys_in_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script_bin = tmp_path / "script-env" / "bin"
    script_bin.mkdir(parents=True)
    codex_path_dir(tmp_path).mkdir(parents=True)
    monkeypatch.setattr(launch_module, "configured_proxy", lambda: "http://proxy:8080")
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.delenv("https_proxy", raising=False)

    spec = launch_spec(
        tmp_path / "codex",
        tmp_path,
        {"deepseek": {"base_url": "https://api.deepseek.com/v1", "api_key": "sk-1"}},
        script_bin,
    )

    path = spec.env["PATH"].split(os.pathsep)
    assert path[:2] == [str(script_bin), str(codex_path_dir(tmp_path))]
    assert spec.env["CODEX_HOME"] == str(tmp_path / "codex" / "home")
    assert spec.env["COSCRIBE_CODEX_KEY_DEEPSEEK"] == "sk-1"
    assert spec.env["HTTPS_PROXY"] == "http://proxy:8080"
    assert spec.argv == (str(tmp_path / "codex"), "app-server")
    assert "sk-1" not in spec.config


def test_changed_files_lists_new_and_modified_only() -> None:
    before = {"a.txt": (1, 10), "b.txt": (2, 20)}
    after = {"a.txt": (1, 10), "b.txt": (3, 30), "c.txt": (1, 40)}

    assert changed_files(before, after) == ["b.txt", "c.txt"]


def _powershell(script: str, flags: str = "-NoProfile -Command") -> str:
    quote = '"' if "'" in script else "'"
    return (
        f"C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe {flags} "
        f"{quote}{script}{quote}"
    )


@pytest.mark.parametrize(
    "script",
    [
        "Get-ChildItem",
        "Get-ChildItem -Recurse -Filter *.csv",
        "gci sub",
        "dir",
        "Get-Content summary.csv",
        "Get-Content -Path summary.csv -TotalCount 5",
        "Get-Content -Path:summary.csv",
        "gc 'my file.csv'",
        "type sub\\a.csv",
        "Select-String -Path summary.csv -Pattern North",
        "sls North summary.csv",
        "Get-Item summary.csv",
        "Get-Location",
        "Test-Path summary.csv",
        "Format-Hex -LiteralPath summary.csv",
        "fhx summary.csv -Count 16",
    ],
)
def test_powershell_reads_of_the_folder_pass(script: str, tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()

    assert reads_only(_powershell(script), str(tmp_path), tmp_path)


@pytest.mark.parametrize(
    "script",
    [
        # A read that goes on to do something else.
        "Format-Hex -LiteralPath ..\\outside.csv",
        "Get-Content summary.csv | Set-Content copy.csv",
        "Get-ChildItem; Remove-Item summary.csv",
        "Get-ChildItem ; Remove-Item summary.csv",
        "Get-Content summary.csv > copy.csv",
        "Get-ChildItem -Path (Get-Location)",
        "Get-Content $env:USERPROFILE\\.ssh\\id_rsa",
        "Get-ChildItem `Remove-Item",
        "Get-ChildItem && Remove-Item x",
        "Get-Content a.csv, b.csv",
        # Not files: providers, a hidden stream, a device.
        "Get-ChildItem env:",
        "Get-Content Env:\\OPENAI_API_KEY",
        "Get-Content -Path:env:SECRET",
        "Get-ChildItem HKLM:\\SOFTWARE",
        "Get-ChildItem Cert:\\CurrentUser\\My",
        "Get-ChildItem Variable:",
        "Get-ChildItem function:",
        "Get-Content summary.csv:hidden",
        "Get-Content CON",
        "Get-Content sub\\nul.txt",
        "Get-Content COM1",
        # Outside the folder, or not a read at all.
        "Get-Content ..\\..\\secret.txt",
        "Get-ChildItem ..",
        "Get-Content /etc/passwd",
        "Get-Content ~\\.netrc",
        "Get-Content \\\\server\\share\\x",
        "Remove-Item summary.csv",
        "Set-Content summary.csv x",
        "Invoke-WebRequest http://example.com",
        "Get-Process",
        ".\\Get-Content x",
        "Get-Content 'unclosed",
    ],
)
def test_other_powershell_is_asked_about(script: str, tmp_path: Path) -> None:
    assert not reads_only(_powershell(script), str(tmp_path), tmp_path)


def test_a_powershell_wrapper_is_only_read_when_it_runs_a_command(tmp_path: Path) -> None:
    folder = str(tmp_path)

    for flags in ("-NoProfile -NonInteractive -Command", "-ExecutionPolicy Bypass -Command"):
        assert reads_only(_powershell("Get-ChildItem", flags), folder, tmp_path)
    assert reads_only("powershell -Command Get-Content summary.csv", folder, tmp_path)
    assert reads_only('pwsh -c "Get-Content summary.csv"', folder, tmp_path)
    # A script file, an encoded command, or a flag coscribe doesn't know.
    assert not reads_only("powershell -File read.ps1", folder, tmp_path)
    assert not reads_only("powershell -EncodedCommand R2V0LUNoaWxkSXRlbQ==", folder, tmp_path)
    assert not reads_only("powershell -WindowStyle Hidden -Command Get-ChildItem", folder, tmp_path)
    assert not reads_only("powershell", folder, tmp_path)


_UTF8 = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8"


@pytest.mark.parametrize("separator", ["\n", "\r\n", "; "])
def test_the_utf8_line_codex_puts_on_every_powershell_command_is_set_aside(
    separator: str, tmp_path: Path
) -> None:
    folder = str(tmp_path)

    assert reads_only(_powershell(f"{_UTF8}{separator}Get-Content summary.csv"), folder, tmp_path)
    assert shell_script(_powershell(f"{_UTF8}{separator}Get-ChildItem")) == "Get-ChildItem"
    # Only that line: what follows it is still read for what it does.
    assert not reads_only(
        _powershell(f"{_UTF8}{separator}Remove-Item summary.csv"), folder, tmp_path
    )
    assert not reads_only(
        _powershell(f"{_UTF8}{separator}Get-Content summary.csv ; Remove-Item x"), folder, tmp_path
    )
    assert not reads_only(_powershell(_UTF8), folder, tmp_path)


@pytest.mark.parametrize(
    ("command", "script"),
    [
        ("powershell.exe -Command 'python -c \"print(1)\"'", 'python -c "print(1)"'),
        ('powershell.exe -Command "python -c \\"print(1)\\""', 'python -c "print(1)"'),
        ("pwsh -c 'Write-Output '\"'\"'hi'\"'\"''", "Write-Output 'hi'"),
        ('powershell.exe -Command python -c "print(1)"', 'python -c "print(1)"'),
    ],
)
def test_a_powershell_script_is_shown_as_it_was_written(
    command: str, script: str, tmp_path: Path
) -> None:
    assert shell_script(command) == script
    assert not reads_only(command, str(tmp_path), tmp_path)


def test_codex_reads_a_providers_extra_headers_from_its_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(launch_module, "configured_proxy", lambda: "")
    providers = {
        "go": {
            "base_url": "https://opencode.ai/inference/go/v1",
            "api_key": "sk-go",
            "header:X-Team": "finance",
        },
        "deepseek": {"base_url": "https://api.deepseek.com/v1", "api_key": "sk-ds"},
    }

    spec = launch_spec(tmp_path / "codex", tmp_path, providers, None)
    again = launch_spec(tmp_path / "codex", tmp_path, providers, None)

    config = tomllib.loads(spec.config)["model_providers"]
    assert config["coscribe_go"]["env_http_headers"] == {
        "x-opencode-session": "COSCRIBE_CODEX_KEY_GO__H0",
        "X-Team": "COSCRIBE_CODEX_KEY_GO__H1",
    }
    assert "env_http_headers" not in config["coscribe_deepseek"]
    assert "http_headers" not in config["coscribe_go"]
    session_id = spec.env["COSCRIBE_CODEX_KEY_GO__H0"]
    assert len(session_id) == 32 and session_id not in spec.config
    # One id per state folder, the same on every start.
    assert again.env["COSCRIBE_CODEX_KEY_GO__H0"] == session_id
    assert launch_spec(tmp_path / "codex", tmp_path / "other", providers, None).env[
        "COSCRIBE_CODEX_KEY_GO__H0"
    ] != session_id
    assert spec.env["COSCRIBE_CODEX_KEY_GO__H1"] == "finance"
    assert "finance" not in spec.config
    # Under the key prefix, so the commands Codex runs don't get them and a change restarts it.
    assert "COSCRIBE_CODEX_KEY_*" in tomllib.loads(spec.config)["shell_environment_policy"][
        "exclude"
    ]
    changed = {**providers, "go": {**providers["go"], "header:X-Team": "sales"}}
    assert launch_spec(tmp_path / "codex", tmp_path, changed, None).fingerprint() != (
        spec.fingerprint()
    )
