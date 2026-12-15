# ruff: noqa: E402
"""A rejected cell proposal survives restart but is never retried automatically."""

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from openpyxl import Workbook, load_workbook

pytest.importorskip("langgraph")

from coscribe.coordinator import build_coordinator_agent
from coscribe.runtime import Environments
from coscribe.runtime_lg.agent import _edit_guard

from .helpers import FakeToolCallingChatModel, _client_lg, _settings


@pytest.mark.parametrize("guarded", [True, False])
def test_only_explicit_reapply_after_review_can_replace_the_peer_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, guarded: bool
) -> None:
    settings = _settings(tmp_path)
    env = Environments(settings.state_dir)
    folder = tmp_path / ("private" if guarded else "workspace")
    folder.mkdir(exist_ok=True)
    if guarded:
        env.allow_for_thread("chat", str(folder), "read-write")
    tools = {t.__name__: t for t in build_coordinator_agent(settings, "chat").tools}
    path = folder / "plan.xlsx"
    name = str(path) if guarded else path.name
    book = Workbook()
    book.active["A1"] = 100
    book.save(path)
    base = hashlib.sha256(path.read_bytes()).hexdigest()
    tools["Read"](name)
    args = {
        "path": name,
        "blocks": [{"sheet": "Sheet", "at": "A1", "rows": [[90]]}],
        "overwrite": True,
    }
    book.active["A1"] = 120
    book.save(path)
    peer = path.read_bytes()
    if guarded:
        guard = _edit_guard(lambda _: path, list(tools.values()))
        request = SimpleNamespace(tool_call={"name": "WriteCells", "args": args, "id": "c"})
        refusal = guard.wrap_tool_call(request, lambda _: pytest.fail("stale call ran"))
        assert refusal.status == "error"
    else:
        with pytest.raises(ValueError, match="Read it again"):
            tools["WriteCells"](**args)
    assert path.read_bytes() == peer

    url = "/api/threads/chat/cell-drafts"
    query = {"path": name}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert (
            client.post(url.replace("chat", "other") + "/review", params=query).status_code == 404
        )
        review = client.post(url + "/review", params=query).json()
        (draft,) = review["drafts"]
        assert draft["base"] == base
        assert {**query, **draft["arguments"]} == args
        assert "120" in review["workbook"]
        assert path.read_bytes() == peer
        apply = f"{url}/{draft['id']}/apply"

        book.active["B1"] = "later"
        book.save(path)
        current = path.read_bytes()
        assert client.post(apply, params={**query, "version": review["version"]}).status_code == 409
        assert path.read_bytes() == current
        fresh = client.post(url + "/review", params=query).json()
        assert fresh["drafts"] == [draft]
        assert "later" in fresh["workbook"]
        if guarded:
            env.allow_for_thread("chat", str(folder), "read")
            assert (
                client.post(apply, params={**query, "version": fresh["version"]}).status_code == 404
            )
            assert path.read_bytes() == current
            env.allow_for_thread("chat", str(folder), "read-write")
        accepted = client.post(apply, params={**query, "version": fresh["version"]})
        assert accepted.status_code == 200, accepted.text
        assert client.post(url + "/review", params=query).status_code == 404
        sheet = load_workbook(path).active
        assert (sheet["A1"].value, sheet["B1"].value) == (90, "later")
