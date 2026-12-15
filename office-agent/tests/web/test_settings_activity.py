"""Settings shows the newest audit decisions first, even as the file grows."""

from pathlib import Path

import pytest

from coscribe.runtime_lg import AuditLog, record_decision

from .helpers import FakeToolCallingChatModel, _client_lg


def test_read_activity_by_chat_and_continue_before_an_append_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = AuditLog(tmp_path / "state")
    url = "/api/settings/activity"

    def record(chat: str, tool: str) -> None:
        record_decision(
            log,
            thread_id=chat,
            tool_name=tool,
            arguments={"token": "private", "text": "日" * 25000},
            decision="reject",
            reason="plan_mode",
        )

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert client.get(url).json() == {"entries": [], "has_file": False, "next_before": None}
        assert client.get(url + "/file").status_code == 404
        assert not log.path.exists()

        record("a", "Write")
        record("b", "CopyFile")
        with log.path.open("ab") as out:
            out.write(b"broken\n")
        record("a", "DeleteFile")
        first = client.get(url, params={"thread_id": "a", "limit": 1}).json()
        assert first["has_file"] and first["next_before"] > 0
        [latest] = first["entries"]
        assert latest["tool_name"] == "DeleteFile"
        assert latest["arguments"]["token"] == "[REDACTED]"
        assert latest["reason"] == "plan_mode" and "Plan mode" in latest["reason_text"]

        record("a", "Edit")
        page = client.get(url, params={"thread_id": "a", "before": first["next_before"]}).json()
        assert [e["tool_name"] for e in page["entries"]] == ["Write"]
        assert page["next_before"] is None
        assert [e["tool_name"] for e in client.get(url).json()["entries"]] == [
            "Edit",
            "DeleteFile",
            "CopyFile",
            "Write",
        ]
        download = client.get(url + "/file")
        assert download.content == log.path.read_bytes()
        assert 'filename="audit.jsonl"' in download.headers["content-disposition"]
