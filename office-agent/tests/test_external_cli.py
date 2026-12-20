"""Real CLI and SDK, synthetic tasks and a loopback-only provider."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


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
import os,sys
from pathlib import Path
def audit(event,args):
    if event=='socket.connect' and isinstance(args[1],tuple):
        if args[1][0] in ('127.0.0.1','::1'):
            return
        raise RuntimeError('offline')
sys.addaudithook(audit)
if 'evals.external' in sys.orig_argv:
    if '--child' in sys.orig_argv:
        Path({str(tmp_path/'worker.pid')!r}).write_text(str(os.getpid()))
    try:
        from evals import run
    except BaseException:
        os._exit(90)
    run.OPENCODE_GO_URL='http://127.0.0.1:{server.server_port}/v1'
    os.environ["OPENCODE_GO_API"]="fake"
"""
    compile(bootstrap, "sitecustomize.py", "exec")
    (tmp_path / "sitecustomize.py").write_text(bootstrap, encoding="utf-8")
    root = Path(__file__).resolve().parents[1]
    env = dict(
        PATH=os.defpath,
        HOME=str(tmp_path),
        PYTHONPATH=os.pathsep.join(
            map(str, [tmp_path, root, root / "src", *root.glob("packages/*/src")])
        ),
    )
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
            cwd=root,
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
    assert launch(bench, 200, "first", "a").wait(120) != 0
    assert path.read_bytes() == first and len(calls) == 1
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
