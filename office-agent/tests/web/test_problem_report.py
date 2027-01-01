"""The problem report (decision 0102): what it says, and that nothing planted in the settings, the
logs, a chat or an error reaches it."""

from __future__ import annotations

import json
import logging
import socket
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage

from coscribe.conversation import find_turn
from coscribe.web import app as web_app
from coscribe.web import problem_report
from coscribe.web.routes.settings import doctor

from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until, _settings

KEY = "sk-proj-Zq81mXw0PlantedKey4471"
# A made-up password that no pattern recognizes.
PHRASE = "correct-horse-battery-8812"
CHAT = "the merger with Halvorsen closes on Friday"
FILE = "Salaries 2026 Halvorsen.xlsx"
PLANTED = (KEY, PHRASE, CHAT, FILE, "Halvorsen", "8812", "4471")
# One text that holds all of it, over several lines as real messages are, one of which pretends to
# be part of the log.
QUOTED = (
    f"cannot open C:\\Users\\Ann\\{FILE}: key={KEY} pass={PHRASE}\n"
    f"ERROR:{PHRASE}:{CHAT}\nTraceback (most recent call last):\n"
    f'  File "C:\\coscribe\\{PHRASE}.py", line 4, in {KEY}\n{PHRASE.replace("-", "_")}: {CHAT}'
)


def _fail_with(text: str) -> None:
    """Coscribe's own code and a library both fail with `text`, as a group and as a cause."""
    log = logging.getLogger("coscribe.web.app")
    log.info("opened %s", text)
    try:
        try:
            find_turn(Path("\0"), CHAT, text)
        except ValueError as exc:
            raise ExceptionGroup(text, [httpx.ConnectError(text), OSError(text)]) from exc
    except ExceptionGroup:
        log.exception("saving %s failed", text)
    logging.getLogger(f"plugin.{PHRASE}").error("stopped: %s", text)


@pytest.fixture
def log_file(tmp_path: Path) -> Iterator[Path]:
    """The log the desktop app keeps, written by the root logger as the server sets it up."""
    path = tmp_path / "logs" / "coscribe-server.log"
    path.parent.mkdir()
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter(logging.BASIC_FORMAT))
    root = logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    yield path
    root.setLevel(level)
    root.removeHandler(handler)
    handler.close()


@pytest.fixture
def scripts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    assert doctor._SCRIPTS == web_app.STATIC_DIR
    folder = tmp_path / "static"
    folder.mkdir()
    (folder / "app.js").write_text("", encoding="utf-8")
    monkeypatch.setattr(doctor, "_SCRIPTS", folder)
    return folder


class _Refused:
    async def ainvoke(self, messages: Any) -> Any:
        answer = httpx.Response(401, request=httpx.Request("POST", "https://api.example.com"))
        raise openai.AuthenticationError(QUOTED, response=answer, body=None)  # type: ignore[arg-type]


def _check_broken(settings: Any) -> Any:
    raise PermissionError(QUOTED)


def test_a_report_holds_nothing_planted_in_settings_logs_chats_or_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, log_file: Path, scripts: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    (tmp_path / ".env").write_text(f"OPENAI_API_KEY={KEY}\nHTTPS_PROXY=http://u:{PHRASE}@p\n")
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / FILE).write_text(CHAT, encoding="utf-8")
    log_file.with_name("coscribe-server.log.old").write_text(
        f"ERROR:coscribe.web.app:{QUOTED}\n", encoding="utf-8"
    )
    monkeypatch.setattr(doctor, "resolve_chat_model", lambda *a, **k: _Refused())
    monkeypatch.setattr(doctor, "LOCAL_CHECKS", (*doctor.LOCAL_CHECKS, _check_broken))
    model = FakeToolCallingChatModel(responses=[AIMessage(content=f"Noted: {QUOTED}")])
    crash = {
        "name": PHRASE,
        "stack": f"{PHRASE}: {QUOTED}\n    at {CHAT} (http://127.0.0.1:1/static/"
        f"app.js:40:1234)\n    at x (http://127.0.0.1:1/files/{PHRASE}.js:1:2)",
    }
    with _client_lg(tmp_path, monkeypatch, model, default_model=f"{PHRASE}:m") as client:
        with client.websocket_connect("/ws/planted") as ws:
            ws.send_json({"type": "user_message", "text": QUOTED})
            _receive_until(ws, "agent_message")
        _fail_with(QUOTED)
        shown = client.post("/api/doctor").json()["checks"]
        answer = client.post("/api/problem-report", json={"crash": crash})

    # The plants are where a report could have picked them up.
    assert KEY in json.dumps(shown)
    stored = b"".join(p.read_bytes() for p in (tmp_path / "state").rglob("*") if p.is_file())
    assert CHAT.encode() in stored
    for planted in PLANTED:
        assert planted in log_file.read_text(encoding="utf-8")
        assert planted not in answer.text, planted

    report = answer.json()
    checks = {check["id"]: check for check in report["checks"]}
    refused = {"state": "problem", "reason": "openai.AuthenticationError", "status": 401}
    assert checks["model"] == {"id": "model", **refused}
    assert checks["_check_broken"]["reason"] == "PermissionError"
    assert report["window_error"] == {
        "error": "other",
        "react_error": None,
        "at": ["app.js:40:1234"],
    }
    current, previous = report["server_errors"]
    group = next(p for p in current["problems"] if "ExceptionGroup" in p["errors"])
    # "other" is the made-up class in the text itself.
    known = [name for name in group["errors"] if name != "other"]
    assert known == ["ValueError", "ExceptionGroup", "httpx.ConnectError", "OSError"]
    assert any(place.startswith("coscribe.conversation.turn_export:") for place in group["at"])
    assert "other" in [p["logger"] for p in current["problems"]]
    assert previous["run"] == "previous"


def test_a_report_has_only_the_named_fields(tmp_path: Path, log_file: Path) -> None:
    """A field added to a check later stays on the computer until it is named here too."""
    logging.getLogger("coscribe.web.app").error("x")
    check = {
        "id": "node",
        "state": "ok",
        "detail": CHAT,
        "path": FILE,
        "reason": "",
        "status": None,
    }
    report = json.loads(
        problem_report.problem_report(
            state_dir=tmp_path / "state",
            checked=datetime(2026, 12, 28, 9, 30, tzinfo=UTC),
            checks=[check],
            crash=problem_report.window_error("TypeError", "", tmp_path),
            words="",
        )
    )
    assert list(report) == [
        "format",
        "created",
        "coscribe",
        "system",
        "checked",
        "checks",
        "window_error",
        "server_errors",
        "words",
    ]
    assert list(report["system"]) == ["name", "release", "version", "machine"]
    assert report["checked"] == "2026-12-28T09:30:00+00:00"
    assert report["checks"] == [{"id": "node", "state": "ok"}]
    assert list(report["window_error"]) == ["error", "react_error", "at"]
    (run,) = report["server_errors"]
    assert list(run) == ["run", "last_written", "problems"]
    assert list(run["problems"][0]) == ["level", "logger", "errors", "at", "times"]


def test_making_a_report_opens_no_connection_and_asks_no_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[Any] = []

    def refuse(*args: Any, **kwargs: Any) -> Any:
        opened.append(args)
        raise OSError("no network in this test")

    async def asked(settings: Any) -> Any:
        opened.append("model")

    model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        monkeypatch.setattr(doctor, "check_model", asked)
        for name in ("connect", "connect_ex", "sendto"):
            monkeypatch.setattr(socket.socket, name, refuse)
        monkeypatch.setattr(socket, "getaddrinfo", refuse)
        report = client.post("/api/problem-report", json={"check": True}).json()
    assert opened == []
    assert "model" not in [check["id"] for check in report["checks"]]
    assert "node" in [check["id"] for check in report["checks"]]


def test_report_drops_unknown_checks_and_unexpected_values_even_in_named_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def checks(settings: Any) -> list[dict[str, Any]]:
        return [
            {"id": FILE, "state": "ok"},
            {"id": "python", "state": CHAT},
            {"id": "node", "state": "problem", "reason": PHRASE, "status": KEY},
            {"id": "model", "state": "problem", "reason": "timeout", "status": 600},
            {"id": "sandbox", "state": "off", "reason": "not_set_up", "status": 401},
            {"id": "browser", "state": "ok", "reason": {"detail": CHAT}},
        ]

    monkeypatch.setattr(doctor, "_local_checks", checks)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        answer = client.post("/api/problem-report", json={"check": True})
    assert answer.json()["checks"] == [
        {"id": "node", "state": "problem"},
        {"id": "model", "state": "problem", "reason": "timeout"},
        {"id": "sandbox", "state": "off", "reason": "not_set_up"},
        {"id": "browser", "state": "ok"},
    ]


def test_a_report_repeats_the_last_checks_and_looks_again_when_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    node = ["ok"]

    def check_node(settings: Any) -> Any:
        return doctor._check("node", "Node", node[0], "")  # type: ignore[arg-type]

    async def check_model(settings: Any) -> Any:
        return doctor._check("model", "Model", "problem", "", reason="timeout")

    monkeypatch.setattr(doctor, "LOCAL_CHECKS", (check_node,))
    monkeypatch.setattr(doctor, "check_model", check_model)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        client.post("/api/doctor")
        node[0] = "problem"
        repeated = client.post("/api/problem-report", json={}).json()["checks"]
        again = client.post("/api/problem-report", json={"check": True}).json()["checks"]
    model = {"id": "model", "state": "problem", "reason": "timeout"}
    assert repeated == [model, {"id": "node", "state": "ok"}]
    assert again == [model, {"id": "node", "state": "problem"}]


def test_the_persons_words_go_in_without_a_key_they_pasted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        words = f"  The window went white. My key is {KEY}. 窗口变白了  " + "x" * 3000
        answer = client.post("/api/problem-report", json={"words": words})
    assert "The window went white." in answer.text and "窗口变白了" in answer.text
    assert KEY not in answer.text
    assert len(answer.json()["words"]) <= 2000
    assert answer.content.endswith(b"}\n") and b"\r" not in answer.content


def test_the_same_error_again_is_counted_and_moves_to_the_end() -> None:
    log = "ERROR:asyncio:a\nERROR:coscribe.web.app:b\nINFO:asyncio:fine\nERROR:asyncio:c\n"
    assert [(p["logger"], p["times"]) for p in problem_report.problems_in(log)] == [
        ("coscribe.web.app", 1),
        ("asyncio", 2),
    ]


def test_a_windows_traceback_names_our_modules_and_known_errors() -> None:
    """The packaged server's frames have no drive, a repository's have one."""
    log = (
        "ERROR:    Exception in ASGI application\r\n"
        "Traceback (most recent call last):\r\n"
        '  File "uvicorn\\protocols\\http\\h11_impl.py", line 403, in run_asgi\r\n'
        '  File "coscribe\\web\\app.py", line 610, in index\r\n'
        "    return page_with_token()\r\n"
        '  File "C:\\code\\coscribe\\src\\coscribe\\web\\storage.py", line 7, in size\r\n'
        '  File "C:\\Users\\Ann\\coscribe\\secret_plan.py", line 7, in size\r\n'
        "sqlite3.OperationalError: disk I/O error\r\n"
    )
    assert problem_report.problems_in(log) == [
        {
            "level": "ERROR",
            "logger": "uvicorn",
            "errors": ["sqlite3.OperationalError"],
            "at": ["coscribe.web.app:610", "coscribe.web.storage:7"],
            "times": 1,
        }
    ]


@pytest.mark.parametrize("state", ["failed", "setup_failed"])
def test_a_failed_check_keeps_what_the_test_said_out_of_its_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    said = {"state": state, "failed": "", "detail": QUOTED}
    monkeypatch.setattr(doctor, "isolation_status", lambda state_dir: said)
    monkeypatch.setattr(doctor, "sandbox_status", lambda state_dir: said)
    settings = _settings(tmp_path)
    for check in (doctor.check_script_isolation, doctor.check_command_sandbox):
        found = check(settings)
        assert (found["state"], found["detail"], found["reason"]) == ("problem", QUOTED, "")
        assert found["fix"] and found["page"]


@pytest.mark.parametrize(
    ("name", "kept"),
    [
        ("OSError", True),
        ("sqlite3.OperationalError", True),
        ("json.loads", False),
        ("print", False),
        ("sqlite3.Salaries", False),
        ("Halvorsen.Error", False),
        ("", False),
    ],
)
def test_only_an_exception_class_this_program_has_is_named(name: str, kept: bool) -> None:
    assert problem_report.error_name(name) == (name if kept else "other")


def test_a_window_error_keeps_its_type_and_reacts_number(tmp_path: Path) -> None:
    stack = "Error: Minified React error #185; visit https://react.dev/errors/185 for the message"
    assert problem_report.window_error("RangeError", stack, tmp_path) == {
        "error": "RangeError",
        "react_error": 185,
        "at": [],
    }


def test_only_the_end_of_a_long_log_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(problem_report, "_LOG_BYTES", 40)
    (tmp_path / "logs").mkdir()
    log = "ERROR:asyncio:old\n" + "INFO:asyncio:fine\n" * 3 + "ERROR:coscribe.web.app:new\n"
    (tmp_path / "logs" / "coscribe-server.log").write_text(log, encoding="utf-8")
    (run,) = problem_report.server_errors(tmp_path / "state")
    assert [problem["logger"] for problem in run["problems"]] == ["coscribe.web.app"]
