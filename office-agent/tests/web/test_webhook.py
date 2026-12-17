"""A task that starts on an event a program on the machine sends it (decision 0040), through the
listener's real socket: the key, the refusals, the sample, the limits and the listener's life."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from coscribe.runtime_lg.audit import AuditLog
from coscribe.tools import ScheduledTriggerStore

from .helpers import FakeToolCallingChatModel, _client_lg, _settings, _wait_for_run_status

_WORKFLOW = {
    "inputs": [{"name": "amount", "label": "Amount", "type": "number"}],
    "steps": [
        {
            "id": "s",
            "title": "Write",
            "kind": "tool",
            "tool": "Write",
            "args": {"path": "amount.txt", "content": "Amount: {{amount}}"},
        }
    ],
}


def _task(client: Any, **watch: Any) -> dict[str, Any]:
    response = client.post(
        "/api/scheduled-tasks",
        json={"name": "Invoices", "kind": "webhook", "at": "", "workflow": _WORKFLOW,
              "approval_mode": "auto", "watch": watch},
    )  # fmt: skip
    assert response.status_code == 200, response.text
    return response.json()


def _key(client: Any, trigger_id: str, new: bool = False) -> str:
    answer = client.post(f"/api/scheduled-tasks/{trigger_id}/webhook/key", json={"new": new})
    assert answer.status_code == 200, answer.text
    return str(answer.json()["key"])


def _send(url: str, key: str | None, body: Any, **headers: str) -> httpx.Response:
    sent = {"Content-Type": "application/json", **headers}
    if key is not None:
        sent["Authorization"] = f"Bearer {key}"
    return httpx.post(url, content=json.dumps(body), headers=sent, timeout=10)


def test_an_event_with_the_key_starts_a_run_and_anything_else_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        task = _task(client, inputs_from={"amount": "total"})
        hook = client.get(f"/api/scheduled-tasks/{task['trigger_id']}/webhook").json()
        assert hook["listening"] and hook["url"].startswith("http://127.0.0.1:")
        assert "key" not in hook
        url, key = hook["url"], _key(client, task["trigger_id"])
        other = url.rsplit("/", 1)[0] + "/nope"

        assert _send(url, None, {"total": 1}).status_code == 401
        assert _send(url, "wrong", {"total": 1}).status_code == 401
        # An unknown task answers as a wrong key does: the answer tells nothing about which exist.
        assert _send(other, key, {"total": 1}).json() == _send(url, "x", {}).json()
        page = _send(url, key, {"total": 1}, Origin="https://example.com")
        assert page.status_code == 403
        not_json = httpx.post(url, content="{}", headers={"Authorization": f"Bearer {key}"})
        assert not_json.status_code == 415
        assert _send(url, key, "x" * 70_000).status_code == 413
        refused = _send(url, key, {"total": "next week"})
        assert refused.status_code == 400 and "Amount needs a number" in refused.json()["error"]
        assert httpx.get(url).status_code == 405

        started = _send(url, key, {"total": 12.5, "id": "inv-1"})
        assert started.status_code == 202, started.text
        run = _wait_for_run_status(client, task["trigger_id"], started.json()["run"])
        assert run["status"] == "completed", run
        assert run["source"] == "webhook" and run["inputs"] == {"amount": 12.5}
        assert run["event"] == {"item": {"total": 12.5, "id": "inv-1"}}

        [listed] = client.get("/api/scheduled-tasks").json()
        assert [m["reason"] for m in listed["webhook"]["missed"]] == [refused.json()["error"]]
        assert listed["webhook"]["last_event"]["status"] == 202
        assert "key" not in json.dumps(listed["webhook"])

        new = _key(client, task["trigger_id"], new=True)
        assert new != key and _send(url, key, {"total": 1}).status_code == 401

    entries = AuditLog(_settings(tmp_path).state_dir).read_all()
    events = [e for e in entries if e.reason == "webhook_event"]
    # Only events that came with the task's key: a request without it never reached a task.
    assert [e.detail for e in events] == ["413", "400", "202"]
    assert all("12.5" not in json.dumps(e.arguments) for e in events)
    assert "next week" not in json.dumps([e.detail for e in events])


def test_a_sample_is_kept_without_running_and_a_paused_task_takes_no_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        task = _task(client)
        trigger_id = task["trigger_id"]
        waiting = client.post(f"/api/scheduled-tasks/{trigger_id}/webhook/sample",
                              json={"waiting": True}).json()  # fmt: skip
        assert waiting["waiting"] is True
        url, key = waiting["url"], _key(client, trigger_id)

        kept = _send(url, key, {"amount": 3, "customer": {"name": "Ada"}})
        assert kept.status_code == 200
        hook = client.get(f"/api/scheduled-tasks/{trigger_id}/webhook").json()
        assert hook["waiting"] is False and hook["sample"]["customer"] == {"name": "Ada"}
        [listed] = client.get("/api/scheduled-tasks").json()
        assert listed["runs"] == []

        client.post(f"/api/scheduled-tasks/{trigger_id}/pause")
        # The last task that takes events is paused: the listener stops.
        with pytest.raises(httpx.ConnectError):
            _send(url, key, {"amount": 1})
        client.post(f"/api/scheduled-tasks/{trigger_id}/resume")
        port = client.get(f"/api/scheduled-tasks/{trigger_id}/webhook").json()["url"]
        assert _send(port, key, {"amount": 1}).status_code == 202


def test_events_over_the_limits_get_429(tmp_path: Path) -> None:

    from coscribe.tools import ScheduledRun
    from coscribe.tools.bookkeeping.scheduled_tasks import create_trigger
    from coscribe.workflow_spec import parse_workflow

    store = ScheduledTriggerStore(_settings(tmp_path).state_dir)
    task = create_trigger(store, name="t", kind="webhook", at="", prompt="", workflow=_WORKFLOW,
                          watch={"per_hour": 2})  # fmt: skip
    specs = list(parse_workflow(_WORKFLOW).inputs)
    one = {"amount": 1}
    # Counted from what the task's file keeps, though the runs list was pruned to nothing.
    for _ in range(2):
        assert store.webhooks.take(task.trigger_id, task.schedule, specs, [], one).status == 202
    over = store.webhooks.take(task.trigger_id, task.schedule, specs, [], one)
    assert over.status == 429 and over.inputs is None
    going = [ScheduledRun(run_id=f"g{n}", thread_id="t", started_at="2000-01-01",
                          source="webhook", status="running") for n in range(3)]  # fmt: skip
    task.schedule.per_hour = 30
    assert store.webhooks.take(task.trigger_id, task.schedule, specs, going, one).status == 429
    assert store.webhooks.take(task.trigger_id, task.schedule, specs, [], one).status == 202


def test_the_key_lives_in_the_keychain_and_goes_with_the_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import create_trigger

    from .helpers import _install_fake_keyring

    keychain = _install_fake_keyring(monkeypatch)
    store = ScheduledTriggerStore(_settings(tmp_path).state_dir)
    task = create_trigger(store, name="t", kind="webhook", at="", prompt="", workflow=_WORKFLOW)
    assert store.webhooks.key(task.trigger_id) is None
    store.webhooks.ensure_key(task.trigger_id)
    key = store.webhooks.key(task.trigger_id)
    assert key and store.webhooks.key(task.trigger_id) == key
    store.webhooks.ensure_key(task.trigger_id)
    assert store.webhooks.key(task.trigger_id) == key
    on_disk = (tmp_path / "state" / "task_memory" / f"{task.trigger_id}.webhook.json").read_text()
    assert key not in on_disk and list(keychain.store.values()) == [key]
    assert store.webhooks.accepts(task.trigger_id, key)
    assert not store.webhooks.accepts(task.trigger_id, key + "x")
    store.delete(task.trigger_id)
    assert keychain.store == {}


def test_only_a_task_with_steps_starts_on_events_and_the_agent_cant_switch_one(
    tmp_path: Path,
) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import (
        build_scheduled_task_tools,
        create_trigger,
    )

    store = ScheduledTriggerStore(_settings(tmp_path).state_dir)
    with pytest.raises(ValueError, match="Only a task with steps can start on an event"):
        create_trigger(store, name="t", kind="webhook", at="", prompt="p")
    task = create_trigger(store, name="t", kind="manual", at="", prompt="", workflow=_WORKFLOW)
    tools = {t.__name__: t for t in build_scheduled_task_tools(store.state_dir)}
    with pytest.raises(ValueError, match="Only the person"):
        tools["EditScheduledTask"](task.trigger_id, kind="webhook")


def test_a_sender_that_stalls_or_nests_deep_gets_an_answer_and_holds_nothing_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import socket
    import time

    from coscribe.web import webhook_listener

    monkeypatch.setattr(webhook_listener, "BODY_SECONDS", 0.5)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        trigger_id = _task(client)["trigger_id"]
        url = client.get(f"/api/scheduled-tasks/{trigger_id}/webhook").json()["url"]
        key = _key(client, trigger_id)
        assert _send(url, key, json.loads("[" * 900 + "]" * 900)).status_code == 400
        deep = httpx.post(url, content="[" * 30_000, headers={"Authorization": f"Bearer {key}",
                          "Content-Type": "application/json"})  # fmt: skip
        assert deep.status_code == 400

        port = int(url.split(":")[2].split("/")[0])
        with socket.create_connection(("127.0.0.1", port)) as stalled:
            stalled.sendall(
                f"POST /hooks/{trigger_id} HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {key}\r\n"
                "Content-Type: application/json\r\nContent-Length: 100\r\n\r\n{\"a\"".encode()
            )
            stalled.settimeout(5)
            assert b" 408 " in stalled.recv(4096).split(b"\r\n")[0] + b" "
            began = time.monotonic()
            assert client.post(f"/api/scheduled-tasks/{trigger_id}/pause").status_code == 200
            assert time.monotonic() - began < 5


def test_a_lost_key_is_never_replaced_by_reading_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from .helpers import _install_fake_keyring

    keychain = _install_fake_keyring(monkeypatch)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        trigger_id = _task(client)["trigger_id"]
        _key(client, trigger_id)
        keychain.store.clear()
        lost = client.post(f"/api/scheduled-tasks/{trigger_id}/webhook/key", json={})
        assert lost.status_code == 409 and "make a new key" in lost.json()["error"]
        assert client.get(f"/api/scheduled-tasks/{trigger_id}/webhook").status_code == 200
        assert keychain.store == {}
        assert _key(client, trigger_id, new=True) == _key(client, trigger_id)


def test_an_edit_that_says_nothing_of_the_events_keeps_their_mapping_and_limit(
    tmp_path: Path,
) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import (
        build_scheduled_task_tools,
        create_trigger,
    )

    store = ScheduledTriggerStore(_settings(tmp_path).state_dir)
    task = create_trigger(store, name="t", kind="webhook", at="", prompt="", workflow=_WORKFLOW,
                          watch={"per_hour": 1, "inputs_from": {"amount": "total"}})  # fmt: skip
    tools = {t.__name__: t for t in build_scheduled_task_tools(store.state_dir)}
    tools["EditScheduledTask"](task.trigger_id, name="Renamed")
    rule = store.load(task.trigger_id).schedule  # type: ignore[union-attr]
    assert (rule.per_hour, rule.inputs_from) == (1, {"amount": "total"})


@pytest.mark.asyncio
async def test_only_the_default_webhook_port_moves_when_busy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import errno
    import socket
    from unittest.mock import AsyncMock

    from coscribe.config import Settings
    from coscribe.web.webhook_listener import WebhookListener

    monkeypatch.delenv("COSCRIBE_WEBHOOK_PORT", raising=False)
    monkeypatch.setattr(WebhookListener, "_wanted", lambda self: True)
    with socket.socket() as busy, socket.socket() as custom:
        try:
            busy.bind(("127.0.0.1", 8790))
            busy.listen()
        except OSError as exc:
            # A program on the test machine can already own the default.
            if exc.errno != errno.EADDRINUSE and getattr(exc, "winerror", None) != 10013:
                raise
        custom.bind(("127.0.0.1", 0))
        custom.listen()
        default = Settings(_env_file=None, state_dir=tmp_path)
        assert default.webhook_port == 8790
        listener = WebhookListener(default, AsyncMock())
        try:
            await listener.sync()
            status = listener.status()
            assert status["listening"] and status["error"] is None
            assert listener.port and listener.port != 8790
            assert status["url"] == f"http://127.0.0.1:{listener.port}/hooks/"
            async with httpx.AsyncClient(trust_env=False) as client:
                assert (await client.get(status["url"] + "test")).status_code == 405
        finally:
            await listener.stop()

        for port in (8790, custom.getsockname()[1]):
            monkeypatch.setenv("COSCRIBE_WEBHOOK_PORT", str(port))
            chosen = Settings(_env_file=None, state_dir=tmp_path)
            fixed = WebhookListener(chosen, AsyncMock())
            try:
                await fixed.sync()
                status = fixed.status()
                assert not status["listening"] and fixed.port is None
                assert str(port) in status["error"] and "Settings" not in status["error"]
            finally:
                await fixed.stop()
