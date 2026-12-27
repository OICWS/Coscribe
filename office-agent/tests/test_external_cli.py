"""Real CLI and SDK, synthetic tasks and a loopback-only provider."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


def _cli_env(root: Path, home: Path) -> dict[str, str]:
    # Windows needs SystemRoot even to start some DLL-backed libraries. Do not
    # solve that by inheriting the caller's keys, proxies or Python configuration.
    env = {name: os.environ[name] for name in ("SYSTEMROOT", "WINDIR") if name in os.environ}
    for folder in ("app-data", "roaming", "local", "temp"):
        (home / folder).mkdir()
    env.update(
        PATH=os.defpath,
        HOME=str(home),
        USERPROFILE=str(home),
        APPDATA=str(home / "roaming"),
        LOCALAPPDATA=str(home / "local"),
        COSCRIBE_APP_DATA_DIR=str(home / "app-data"),
        TEMP=str(home / "temp"),
        TMP=str(home / "temp"),
        TMPDIR=str(home / "temp"),
        PYTHON_KEYRING_BACKEND="keyring.backends.fail.Keyring",
        PYTHONPATH=os.pathsep.join(
            map(str, [home, root, root / "src", *root.glob("packages/*/src")])
        ),
    )
    return env


def test_cli_environment_keeps_system_paths_but_not_user_configuration(tmp_path, monkeypatch):
    for name in (
        "SYSTEMROOT",
        "WINDIR",
        "OPENCODE_GO_API_KEY",
        "DEEPSEEK_API_KEY",
        "HTTPS_PROXY",
        "PYTHONHOME",
        "COSCRIBE_APP_DATA_DIR",
    ):
        monkeypatch.setenv(name, f"synthetic-{name}")
    env = _cli_env(Path(__file__).resolve().parents[1], tmp_path)
    assert env["SYSTEMROOT"] == "synthetic-SYSTEMROOT"
    assert env["WINDIR"] == "synthetic-WINDIR"
    assert not {"OPENCODE_GO_API_KEY", "DEEPSEEK_API_KEY", "HTTPS_PROXY", "PYTHONHOME"} & env.keys()
    for name in (
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "COSCRIBE_APP_DATA_DIR",
        "TEMP",
        "TMP",
        "TMPDIR",
    ):
        assert Path(env[name]).is_relative_to(tmp_path)
        assert Path(env[name]).is_dir()
    assert env["PYTHON_KEYRING_BACKEND"] == "keyring.backends.fail.Keyring"


@pytest.fixture
def cli(tmp_path):
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    for name in ("a", "b"):
        (tasks / f"officeval_{name}.json").write_text(
            json.dumps(dict(id=f"officeval_{name}", instruction="Reply OK", origin_files=[]))
        )
        folder = tasks / name
        (folder / "environment").mkdir(parents=True)
        (folder / "instruction.md").write_text("Reply OK")
        tests = folder / "tests"
        tests.mkdir()
        (tests / "task_metadata.json").write_text("{}")
        (tests / "test_outputs.py").write_text("def test_required():\n    assert False\n")
    calls = []
    started = threading.Event()
    release = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            calls.append(self.path)
            first = len(calls) == 1
            status = self.server.status
            started.set()
            if first:
                release.wait(90)
            self.send_response(status)
            self.send_header(
                "Content-Type", "application/json" if status != 200 else "text/event-stream"
            )
            self.end_headers()
            if status != 200:
                self.wfile.write(b'{"error":{"message":"fake provider"}}')
                return
            delta = {"role": "assistant", "content": "OK"}
            if self.server.tool and first:
                delta = {
                    "role": "assistant",
                    "tool_calls": [
                        dict(
                            index=0,
                            id="call_a",
                            type="function",
                            function=dict(name="Glob", arguments='{"pattern":"*"}'),
                        )
                    ],
                }
            chunk = dict(
                id="stub",
                object="chat.completion.chunk",
                created=1,
                model="deepseek-v4.1-flash",
                choices=[
                    dict(
                        index=0,
                        delta=delta,
                        finish_reason="tool_calls" if "tool_calls" in delta else "stop",
                    )
                ],
            )
            self.wfile.write(f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.tool = False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # Change only the provider address. Fail closed even if another client tries to connect.
    bootstrap = f"""
import os,sys,traceback
from pathlib import Path
def audit(event,args):
    if event=='socket.connect' and isinstance(args[1],tuple):
        if args[1][0] in ('127.0.0.1','::1'):
            return
        raise RuntimeError('offline')
sys.addaudithook(audit)
if 'evals.external' in sys.orig_argv:
    if '--child' in sys.orig_argv:
        Path({str(tmp_path / "worker.pid")!r}).write_text(str(os.getpid()))
    try:
        from evals import run
    except BaseException:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(90)
    run.OPENCODE_GO_URL='http://127.0.0.1:{server.server_port}/v1'
    os.environ["OPENCODE_GO_API"]="fake"
"""
    compile(bootstrap, "sitecustomize.py", "exec")
    (tmp_path / "sitecustomize.py").write_text(bootstrap, encoding="utf-8")
    root = Path(__file__).resolve().parents[1]
    env = _cli_env(root, tmp_path)
    children = []

    def launch(bench, status, out, ids="a,b"):
        server.status = status
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "evals.external",
                "--bench",
                bench,
                "--tasks",
                ids,
                "--out",
                str(tmp_path / out),
                "--data",
                str(tmp_path),
                "--grader",
                str(tmp_path),
                "--model",
                "opencode:deepseek-v4.1-flash",
                "--jobs",
                "1",
                "--script-mode",
                "deny",
                "--stop-file",
                str(tmp_path / "stop"),
            ],
            env=env,
            cwd=tmp_path,
        )
        children.append(proc)
        return proc

    try:
        yield launch, calls, started, release, server
    finally:
        for p in children:
            if p.poll() is None:
                p.kill()
                p.wait()
        release.set()
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize(
    "first,other,status", [("officeval", "docops", 402), ("docops", "officeval", 429)]
)
def test_shared_stop(cli, tmp_path, first, other, status):
    launch, calls, _, release, _ = cli
    release.set()
    assert launch(first, status, "first").wait(120) == 1
    assert calls == ["/v1/chat/completions"]
    assert launch(other, 200, "other").wait(120) != 0
    assert len(calls) == 1
    for path, n in [("first", 1), ("other", 2)]:
        summary = json.loads((tmp_path / path / "summary.json").read_text())
        assert summary["graded"] == 0 and summary["not_run"] == n
        assert summary["stop_reason"] == f"model: HTTP {status}"


@pytest.mark.parametrize("bench", ["officeval", "docops"])
def test_miss_and_preserve(cli, tmp_path, bench):
    launch, calls, _, release, _ = cli
    release.set()
    assert launch(bench, 200, "first", "a").wait(120) == 0
    path = tmp_path / "first" / "summary.json"
    first = path.read_bytes()
    assert json.loads(first)["mean_score"] == 0
    task = next(path.parent.glob("*/result.json")).parent
    artifacts = {
        file: file.read_bytes()
        for file in (path, task / "result.json", task / "grade.json", task / "inputs.json")
    }
    assert launch(bench, 200, "first", "a").wait(120) != 0
    assert all(file.read_bytes() == content for file, content in artifacts.items())
    # A crashed first attempt may have made a task directory without a summary.
    unfinished = tmp_path / "unfinished" / task.name
    unfinished.mkdir(parents=True)
    partial = unfinished / "partial"
    partial.write_bytes(b"interrupted first attempt")
    assert launch(bench, 200, "unfinished", "a").wait(120) != 0
    assert partial.read_bytes() == b"interrupted first attempt"
    assert not (unfinished.parent / "summary.json").exists()
    assert len(calls) == 1
    assert launch(bench, 503, "broken").wait(120) != 0
    summary = json.loads((tmp_path / "broken" / "summary.json").read_text())
    assert summary["graded"] == 0 and summary["not_run"] == 1 and len(calls) == 2


@pytest.mark.skipif(sys.platform != "linux", reason="Linux evaluation containers")
@pytest.mark.parametrize("bench", ["officeval", "docops"])
def test_kill_supervisor(cli, tmp_path, bench):
    import time

    launch, calls, started, release, server = cli
    server.tool = True
    proc = launch(bench, 200, "first")
    assert started.wait(90)
    child = Path("/proc") / (tmp_path / "worker.pid").read_text() / "status"
    assert child.exists()
    proc.kill()
    proc.wait()
    release.set()
    for _ in range(100):
        try:
            if "State:\tZ" in child.read_text():
                break
        except (FileNotFoundError, ProcessLookupError):
            break
        time.sleep(0.05)
    else:
        pytest.fail("model worker survived its supervisor")
    assert len(calls) == 1


def test_in_flight_peer_cannot_continue_after_limit(cli, tmp_path):
    launch, calls, started, release, server = cli
    server.tool = True
    waiting = launch("officeval", 200, "waiting")
    assert started.wait(90)
    assert launch("docops", 429, "limited").wait(90) == 1
    release.set()
    assert waiting.wait(90) == 1
    assert len(calls) == 2
    for folder in ("waiting", "limited"):
        result = json.loads((tmp_path / folder / "summary.json").read_text())
        assert result["stop_reason"] == "model: HTTP 429"
        assert result["not_run"] == 1 and result["graded"] == 0


def test_grader_dependency_missing_inside_check(cli, tmp_path):
    launch, calls, _, release, _ = cli
    release.set()
    (tmp_path / "tasks/a/tests/test_outputs.py").write_text(
        "def test_submission():\n    import fake_missing_grader_dependency_1234\n"
    )
    assert launch("docops", 200, "broken").wait(120) == 1
    summary = json.loads((tmp_path / "broken/summary.json").read_text())
    assert summary["graded"] == 0 and summary["not_run"] == 1 and len(calls) == 1
