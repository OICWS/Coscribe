"""Offline checks for the public benchmark runner."""

import argparse
import asyncio
import contextlib
import io
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from evals import external, run


@pytest.mark.parametrize("status", [402, 429, None])
def test_external_provider_stop(tmp_path, monkeypatch, status):
    from langchain_openai import ChatOpenAI
    from openai import APIStatusError

    from coscribe.conversation import session

    starts, requests, blocked = [], [], []

    def send(request):
        requests.append(request.url.host)
        return httpx.Response(
            status,
            headers={
                "Retry-After": "12",
                "x-opencode-log-id": "log_abc123-456",
                "X-Request-ID": "req_456",
                "Authorization": "Bearer private-marker",
                "Set-Cookie": "private-marker",
            },
            json={
                "error": {
                    "message": "private-marker",
                    "code": "rate_limit_exceeded" if status == 429 else "private-marker",
                }
            },
        )

    def fake_model(*args):
        transport = httpx.MockTransport(send)
        return ChatOpenAI(
            model="fake",
            api_key="fake",
            base_url="https://example.invalid",
            http_client=httpx.Client(transport=transport),
            http_async_client=httpx.AsyncClient(transport=transport),
        )

    monkeypatch.setattr(session, "resolve_chat_model", fake_model)

    class Recover:
        async def handle_user_message(self, brief, recorder):
            chat = session.resolve_chat_model(run.DEFAULT_MODEL)
            if status:
                with pytest.raises(APIStatusError):
                    await chat.ainvoke("test")
                with pytest.raises(RuntimeError, match="evaluation stopped"):
                    await chat.ainvoke("recover")
                blocked.append(True)
            else:
                text = "HTTP 402/429 billing quota"
                await recorder.send_json(dict(type="agent_message", text=text))
                await recorder.send_json(
                    dict(type="tool_result", tool_name="Fetch", result=text, is_error=True)
                )
                await recorder.send_json(dict(type="error", message=text))
                chat.callbacks[0].on_llm_error(RuntimeError(text))

    monkeypatch.setattr(run, "_build_session", lambda *a: Recover())
    tasks = [external.ExternalTask(name, "", [], lambda *_: {"score_fraction": 1}) for name in "AB"]

    async def child(task, task_id, argv):
        starts.append(task_id)
        # Keep the real child entry point and model callbacks, with the offline transport.

        def launch():
            with contextlib.redirect_stdout(io.StringIO()) as output:
                external.main([*argv, "--tasks", task_id, "--child"])
            return json.loads(output.getvalue().splitlines()[-1])

        return await asyncio.to_thread(launch)

    monkeypatch.setattr(external, "_in_child", child)
    monkeypatch.setattr(
        external, "spreadsheet_tasks", lambda d, g, w, p, **kw: [t for t in tasks if t.name in w]
    )
    code = external.main(
        [
            "--bench",
            "spreadsheetbench",
            "--data",
            ".",
            "--grader",
            ".",
            "--out",
            str(tmp_path),
            "--jobs",
            "1",
            "--tasks",
            "A,B",
        ]
    )
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert starts == (["A"] if status else ["A", "B"])
    assert requests == (["example.invalid"] if status else [])
    assert blocked == ([True] if status else [])
    assert code == int(bool(status))
    assert summary["stop_reason"] == (f"model: HTTP {status}" if status else None)
    assert summary["not_run"] == int(bool(status))
    if status:
        result = json.loads((tmp_path / "A/result.json").read_text())
        event = summary["provider_error"]
        assert result["provider_error"] == event
        assert event["http_status"] == status
        assert event["error_type"] == (
            "OpenAIRateLimitError" if status == 429 else "APIStatusError"
        )
        assert event["request_id"] == "req_456"
        assert event.get("error_code") == ("rate_limit_exceeded" if status == 429 else None)
        assert event["retry_after"] == "12"
        assert event["x_opencode_log_id"] == "log_abc123-456"
        assert datetime.fromisoformat(event["utc"]).tzinfo == UTC
        assert not any("private-marker" in f.read_text() for f in tmp_path.rglob("*.json"))
    else:
        assert "provider_error" not in summary
    assert summary["graded"] == (0 if status else 2)
    assert summary["script_mode"] == "preapprove"


@pytest.mark.asyncio
async def test_historical_scripts(tmp_path: Path, monkeypatch):
    from unittest.mock import Mock

    from langchain_core.messages import AIMessage
    from openpyxl import load_workbook

    from coscribe.conversation import session
    from coscribe.tools.exec import node_scripts, scripts

    from .web.helpers import FakeToolCallingChatModel, _tool_call

    execute = Mock(side_effect=AssertionError("script reached execution"))
    monkeypatch.setattr(scripts, "_run_python_script", execute)
    monkeypatch.setattr(node_scripts, "_run_node_script", execute)
    calls = [
        _tool_call("py", "RunPython", {"script": "print(42)", "description": "test"}),
        _tool_call(
            "js",
            "RunNode",
            {"script": "console.log(42)", "description": "test"},
        ),
        _tool_call(
            "write",
            "UseTool",
            {
                "name_2": "WriteCells",
                "arguments": {
                    "path": "output.xlsx",
                    "blocks": [{"sheet": "Data", "at": "A1", "rows": [[42]]}],
                },
            },
        ),
    ]
    model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[c]) for c in calls]
        + [AIMessage(content="done")]
    )
    monkeypatch.setattr(session, "resolve_chat_model", lambda *a, **kw: model)
    monkeypatch.setattr(run, "eval_providers", lambda: {})
    build = run._build_session
    monkeypatch.setattr(run, "_build_session", lambda *a: build(*a, window=64000))
    task = external.ExternalTask("sb-test", "test", [], lambda *_: {})
    args = argparse.Namespace(
        model="fake:model",
        effort="low",
        timeout=30,
        script_mode="deny",
        stop_file=tmp_path / "stop",
    )
    result = await external.run_one(task, tmp_path, args)
    workspace = tmp_path / task.name / "workspace"
    refusal = (
        "Auto mode blocked this: No one is available to approve this -- this is an unattended run."
    )
    assert result["script_mode"] == "deny"
    assert result["tool_errors"] == [f"{tool}: {refusal}" for tool in ("RunPython", "RunNode")]
    execute.assert_not_called()
    assert load_workbook(workspace / "output.xlsx")["Data"]["A1"].value == 42


def test_parallel_stop_before_failing_child_exits(tmp_path, monkeypatch):
    starts = []
    tasks = [external.ExternalTask(name, "", [], lambda *_: {}) for name in "ABC"]
    monkeypatch.setattr(external, "spreadsheet_tasks", lambda *a, **kw: tasks)
    both_started = asyncio.Event()
    published = asyncio.Event()

    async def child(task, task_id, argv):
        starts.append(task_id)
        limit = external.ProviderLimit(Path(argv[argv.index("--stop-file") + 1]))
        if task_id == "A":
            await both_started.wait()
            response = httpx.Response(429, request=httpx.Request("POST", "https://example.invalid"))
            limit.model_error(
                httpx.HTTPStatusError("slow", request=response.request, response=response)
            )
            published.set()
            await asyncio.sleep(0)
        elif task_id == "B":
            both_started.set()
            await published.wait()
            assert limit.is_stopped()
        return dict(
            task=task_id,
            status="stopped",
            score_fraction=None,
            cost=None,
            wall_seconds=0,
            model_calls=0,
        )

    monkeypatch.setattr(external, "_in_child", child)
    code = external.main(
        [
            "--bench",
            "spreadsheetbench",
            "--data",
            ".",
            "--grader",
            ".",
            "--out",
            str(tmp_path),
            "--jobs",
            "2",
            "--tasks",
            "A,B,C",
            "--script-mode",
            "deny",
        ]
    )
    assert starts == ["A", "B"]
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert code == 1 and summary["not_run"] == 1
    assert summary["stop_reason"] == "model: HTTP 429"
    assert summary["script_mode"] == "deny"
    assert [row["task"] for row in summary["rows"]] == ["A", "B"]


def test_diagnostic_check(tmp_path, capsys, monkeypatch):
    ids = external.split_tasks("spreadsheetbench", "dev")[:12]
    entries = []
    for name in ids:
        folder = tmp_path / name
        folder.mkdir()
        for file in ("initial.xlsx", "golden.xlsx"):
            (folder / file).touch()
        entries.append(
            dict(
                id=name,
                instruction="test",
                instruction_type="cell",
                spreadsheet_path=name,
                answer_position="A1",
            )
        )
    (tmp_path / "dataset.json").write_text(json.dumps(entries))
    (tmp_path / "evaluation").mkdir()
    (tmp_path / "evaluation/evaluation.py").touch()
    out = tmp_path / "out"
    monkeypatch.setattr(external, "run_all", lambda *a: pytest.fail("started batch"))
    args = [
        "--check-diagnostic",
        "--bench",
        "spreadsheetbench",
        "--data",
        str(tmp_path),
        "--grader",
        str(tmp_path),
        "--out",
        str(out),
        "--jobs",
        "1",
        "--script-mode",
        "deny",
        "--tasks",
    ]
    assert external.main([*args, ",".join(ids)]) == 0
    assert json.loads(capsys.readouterr().out)["tasks"] == ids
    assert not out.exists()
    with pytest.raises(SystemExit):
        external.main([*args, ",".join([ids[0]] * 12)])


def test_only_structured_provider_codes_stop_a_batch(tmp_path):
    from openai import BadRequestError

    signal = tmp_path / "stop"
    limit = external.ProviderLimit(signal)
    response = httpx.Response(400, request=httpx.Request("POST", "https://example.invalid"))
    limit.model_error(BadRequestError("HTTP 402/429 billing", response=response, body=None))
    assert not limit.is_stopped()
    limit.model_error(
        BadRequestError("private", response=response, body={"code": "insufficient_balance"})
    )
    assert signal.read_text() == "model: insufficient_balance"


@pytest.mark.parametrize("retry", ["Wed, 21 Oct 2015 07:28:00 GMT", "untrusted extra text"])
def test_first_provider_event_has_only_safe_metadata(tmp_path, retry):
    signal = tmp_path / "stop"
    request = httpx.Request("POST", "https://example.invalid/private-marker")
    first = external.ProviderLimit(signal)
    second = external.ProviderLimit(signal)
    for limit, log_id in [(first, "Bearer private-marker"), (second, "log_later")]:
        response = httpx.Response(
            429,
            request=request,
            headers={
                "retry-after": retry,
                "x-opencode-log-id": log_id,
                "x-request-id": "sk-private-marker",
            },
        )
        limit.model_error(
            httpx.HTTPStatusError("private-marker", request=request, response=response)
        )
    assert first.is_stopped() and second.is_stopped()
    assert first.event["error_type"] == "HTTPStatusError"
    assert second.event is None
    assert "x_opencode_log_id" not in first.event
    assert first.event.get("retry_after") == (retry if retry.startswith("Wed") else None)
    assert "private-marker" not in json.dumps(first.event)
