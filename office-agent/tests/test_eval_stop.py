"""Offline controls for the shared subscription, including dots's two-task preflight."""

import argparse
import asyncio
import json
import socket
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from evals import run
from evals.fidelity import opencode

WARNINGS = (
    "HTTP 429",
    "Quota warning",
    "BILLING warning",
    "402 Insufficient Balance",
    "Insufficient Balance",
)


def _reason(warning: str) -> str:
    return "HTTP 402" if warning.startswith("402") else warning


@pytest.mark.parametrize("arm", ["coscribe", "bare", "officecli", "anthropic"])
@pytest.mark.parametrize("warning", WARNINGS)
def test_first_answer_stops_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, arm: str, warning: str
) -> None:
    calls = []

    async def fail(task: run.Task, out: Path, *args: Any) -> dict[str, Any]:
        calls.append(task.name)
        result = dict(
            status="error",
            error=warning,
            model_calls=0,
            tool_call_count=0,
            messages=[],
            wall_seconds=0,
            cost=0,
        )
        (out / task.name).mkdir(exist_ok=True)
        (out / task.name / "result.json").write_text(json.dumps(result), encoding="utf-8")
        return result

    monkeypatch.setattr(run, "run_task", fail)
    [task] = run.discover("04", kind="docx")
    tasks = [replace(task, name=name) for name in "AB"]
    args = argparse.Namespace(jobs=1, model="", effort="", timeout=1, language="")
    baseline = None if arm == "coscribe" else run.OpenCode(arm, {}, None, "")
    stopped = asyncio.run(run.run_all(args, tasks, tmp_path, baseline))
    assert calls == ["A"]
    assert stopped
    assert json.loads((tmp_path / "A/result.json").read_text(encoding="utf-8"))["error"] == warning


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
@pytest.mark.parametrize("warning", WARNINGS)
def test_live_pipe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stream: str, warning: str
) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fake")
    script = f"""
import sys, time
from pathlib import Path
sys.stdin.read()
stream = sys.{stream}
stream.write('secret ' + {warning[:2]!r})
stream.flush()
time.sleep(.05)
stream.write({warning[2:]!r})
stream.flush()
time.sleep(2)
Path("retry").touch()
"""
    monkeypatch.setattr(opencode, "COMMAND", (sys.executable, "-c", script))
    assert (
        run.main(
            [
                "--kind",
                "docx",
                "--tasks",
                "04,07",
                "--out",
                str(tmp_path),
                "--arm",
                "bare",
                "--jobs",
                "1",
                "--timeout",
                "10",
            ]
        )
        == 1
    )
    [path] = tmp_path.glob("*/result.json")
    result = json.loads(path.read_text(encoding="utf-8"))
    assert result["status"] == "error"
    assert _reason(warning).lower() in result["error"].lower()
    assert stream in result["error"] and "secret" not in result["error"]
    assert not (path.parent / "workspace/retry").exists()


@pytest.mark.parametrize("failed", [False, True])
@pytest.mark.parametrize("shown", ["data:image/png;base64,Tft+429/+Q59", "Our billing quota"])
def test_only_a_failed_tool_can_pass_on_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shown: str, failed: bool
) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fake")
    state = {"status": "completed", "output": shown}
    if failed:
        state = {"status": "error", "error": "HTTP 429"}
    # One event arrives in pieces, and no piece after the first says what it belongs to.
    script = f"""
import json, sys, time
sys.stdin.read()
event = json.dumps(
    dict(type="tool_use", part=dict(tool="read", state={state!r})), separators=(",", ":")
)
for start in range(0, len(event), 60):
    sys.stdout.write(event[start : start + 60])
    sys.stdout.flush()
    time.sleep(.02)
print()
print(json.dumps(dict(type="text", part=dict(text="Billing is done.")), separators=(",", ":")))
"""
    monkeypatch.setattr(opencode, "COMMAND", (sys.executable, "-c", script))
    arguments = f"--kind docx --tasks 04 --arm bare --timeout 10 --out {tmp_path}".split()
    assert run.main(arguments) == int(failed)
    [path] = tmp_path.glob("*/result.json")
    result = json.loads(path.read_text(encoding="utf-8"))
    # The stand-in reports no usage, which is an error of its own.
    assert ("HTTP 429 warning" in result["error"]) == failed


@pytest.mark.parametrize(
    "source,warning",
    [("model", warning) for warning in WARNINGS] + [("tool", "HTTP 429"), ("session", "HTTP 429")],
)
@pytest.mark.parametrize("provider", ["opencode", "deepseek"])
def test_client_warning_survives_session_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str, warning: str, provider: str
) -> None:
    import httpx
    from openai import APIStatusError, AsyncOpenAI, BadRequestError, RateLimitError

    from coscribe.conversation import session

    def offline(*args: Any, **kwargs: Any) -> None:
        pytest.fail("unexpected network access")

    calls = []
    blocked = []
    model = f"{provider}:deepseek-v4.1-flash"
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fake")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "fake")

    async def reject(client: Any, *args: Any, **kwargs: Any) -> None:
        calls.append(client.max_retries)
        if source != "model":
            raise RuntimeError("unexpected SDK request")
        status, exception, message = 400, BadRequestError, warning
        if warning == "HTTP 429":
            status, exception, message = 429, RateLimitError, "slow down"
        elif warning.startswith("402"):
            status, exception, message = 402, APIStatusError, "Insufficient Balance"
        response = httpx.Response(status, request=httpx.Request("POST", "https://example.invalid"))
        raise exception(message, response=response, body=None)

    class Recover:
        async def handle_user_message(self, _brief: str, recorder: run.Recorder) -> None:
            chat = session.resolve_chat_model(model, run.eval_providers())
            assert isinstance(chat.root_async_client, AsyncOpenAI)
            monkeypatch.setattr(type(chat.root_async_client), "request", reject)
            if source == "tool":
                tool = {"tool_name": "UseTool", "arguments": {"name": "Fetch"}}
                await recorder.send_json({"type": "tool_started", **tool})
                await recorder.send_json(
                    {
                        "type": "tool_result",
                        **tool,
                        "is_error": True,
                        "result": "x" * 301 + " " + warning,
                    }
                )
            elif source == "session":
                await recorder.send_json({"type": "error", "message": warning})
            else:
                with pytest.raises(APIStatusError):
                    await chat.ainvoke("test")
            try:
                await chat.ainvoke("test")
            except RuntimeError as exc:
                blocked.append(str(exc))

    monkeypatch.setattr(run, "_build_session", lambda *_: Recover())
    # On Windows asyncio needs socket.connect to create its own wakeup socket pair.
    with asyncio.Runner() as runner:
        monkeypatch.setattr(asyncio, "run", runner.run)
        monkeypatch.setattr(socket.socket, "connect", offline)
        monkeypatch.setattr(socket.socket, "connect_ex", offline)
        monkeypatch.setattr(socket, "getaddrinfo", offline)
        exit_code = run.main(
            [
                "--kind",
                "docx",
                "--tasks",
                "04,07",
                "--out",
                str(tmp_path),
                "--model",
                model,
                "--jobs",
                "1",
            ]
        )
    assert calls == ([0] if source == "model" else [])
    assert blocked == ["evaluation stopped"]
    assert exit_code == 1
    [path] = tmp_path.glob("*/result.json")
    result = json.loads(path.read_text(encoding="utf-8"))
    assert result["status"] == "error"
    assert _reason(warning).lower() in result["error"].lower()


@pytest.mark.parametrize("status", [402, 429])
def test_token_counts_are_not_status_codes(status: int) -> None:
    from threading import Event

    from evals.limits import Limit

    limit = Limit(Event())
    counts = f'{{"input": {status}, "output":{status}, "cost":0.{status}}}'
    assert not limit.observe(counts.encode(), "stdout")
    assert limit.observe(f'{{"statusCode":{status}}}'.encode(), "stdout")
    assert limit.warning == f"stdout: HTTP {status} warning"
