# ruff: noqa: E402
"""Web tests: the Artifacts page's list."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import AIMessage

from coscribe.web.routes import artifacts as artifact_routes

from .helpers import FakeToolCallingChatModel, _client_lg, _run_turn, _tool_call

# A turn that wrote "x" into an Office file hears that it doesn't open, and answers again.
_DONE_TWICE = [AIMessage(content="done"), AIMessage(content="done")]


def _made(*paths: str) -> AIMessage:
    calls = [_tool_call(f"c{i}", "Write", {"path": p, "content": "x"}) for i, p in enumerate(paths)]
    return AIMessage(content="", tool_calls=calls)


def test_the_artifacts_route_lists_what_the_conversations_created_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    fake_model = FakeToolCallingChatModel(
        responses=[
            # A lock file PowerPoint leaves, a plain note, and a Word and an Excel file are not
            # artifacts.
            _made("deck.pptx", "report.docx", "numbers.xlsx", "notes.md", "~$deck2.pptx"),
            *_DONE_TWICE,
            _made("later.pptx"),
            *_DONE_TWICE,
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        assert client.get("/api/artifacts").json() == []  # no conversation has run
        _run_turn(client, "t_one", "make things")
        first = client.get("/api/artifacts").json()
        _run_turn(client, "t_two", "one more")
        (tmp_path / "workspace" / "deck.pptx").unlink()
        second = client.get("/api/artifacts").json()

    assert {a["name"]: a["kind"] for a in first} == {"deck": "slides"}
    assert all(a["id"] and a["modified_at"] and a["path"].startswith(a["name"]) for a in first)
    # The new conversation's file is listed, and the deck taken from the disk is not.
    assert {a["name"] for a in second} == {"later"}


def test_a_file_a_conversation_only_edited_is_not_an_artifact_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "theirs.pptx").write_bytes(b"x")
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call("c1", "replace_pptx_text", {"path": "theirs.pptx", "old": "a"})
                ],
            ),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_one", "fix their file")
        assert client.get("/api/artifacts").json() == []


def test_an_artifact_outlives_its_conversation_and_opens_in_a_new_one_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    fake_model = FakeToolCallingChatModel(
        # The second "done" answers the note that the "x" deck doesn't open.
        responses=[_made("report.html", "deck.pptx"), *_DONE_TWICE]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_one", "make things")
        listed = {a["name"]: a["id"] for a in client.get("/api/artifacts").json()}
        alive = client.post(f"/api/artifacts/{listed['report']}/open").json()
        assert client.delete("/api/threads/t_one").status_code == 200
        gone = client.post(f"/api/artifacts/{listed['report']}/open").json()
        after = client.get("/api/artifacts").json()
        unknown = client.post("/api/artifacts/nope/open")
        no_thumb = client.get(f"/api/artifacts/{listed['report']}/thumbnail")

    assert alive == {"thread_id": "t_one", "path": "report.html"}
    assert gone["thread_id"] not in ("t_one", "") and gone["path"] == "report.html"
    assert {a["name"] for a in after} == {"report", "deck"}
    assert unknown.status_code == 404
    assert no_thumb.status_code == 404


def test_the_menu_renames_copies_and_deletes_an_artifact_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    sent: list[str] = []
    monkeypatch.setattr("send2trash.send2trash", lambda path: (sent.append(path), None)[1])
    fake_model = FakeToolCallingChatModel(
        responses=[_made("report.pptx", "plan.pptx"), *_DONE_TWICE]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_one", "make things")
        ids = {a["name"]: a["id"] for a in client.get("/api/artifacts").json()}
        renamed = client.post(f"/api/artifacts/{ids['report']}/rename", json={"name": "Q3 report"})
        taken = client.post(f"/api/artifacts/{ids['report']}/rename", json={"name": "plan"})
        copied = client.post(f"/api/artifacts/{ids['report']}/duplicate")
        found = client.get(
            "/api/artifacts/lookup", params={"thread_id": "t_one", "path": "Q3 report.pptx"}
        )
        other = client.get(
            "/api/artifacts/lookup", params={"thread_id": "t_one", "path": "nothing.pptx"}
        )
        deleted = client.delete(f"/api/artifacts/{ids['plan']}")
        names = {a["name"] for a in client.get("/api/artifacts").json()}
        missing = client.delete("/api/artifacts/nope")

    assert renamed.json()["name"] == "Q3 report" and renamed.json()["id"] == ids["report"]
    assert (tmp_path / "workspace" / "Q3 report.pptx").is_file()
    assert found.json()["id"] == ids["report"] and other.status_code == 404
    assert taken.status_code == 409
    assert copied.json()["name"] == "Q3 report copy"
    assert deleted.status_code == 200 and sent == [str(tmp_path / "workspace" / "plan.pptx")]
    assert names == {"Q3 report", "Q3 report copy"}
    assert missing.status_code == 404


def _outputs(client: Any, thread: str) -> list[str]:
    return [o["path"] for o in client.get(f"/api/threads/{thread}/activity").json()["outputs"]]


def test_a_conversation_follows_its_renamed_file_never_the_one_at_the_old_path_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    fake_model = FakeToolCallingChatModel(
        responses=[
            _made("report.pptx"),
            *_DONE_TWICE,
            AIMessage(content="", tool_calls=[_tool_call("r1", "Read", {"path": "report.pptx"})]),
            AIMessage(content="read"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:

        def download(path: str, thread: str = "t_one", **more: Any) -> Any:
            url = f"/api/threads/{thread}/files/download"
            return client.get(url, params={"path": path, **more})

        _run_turn(client, "t_one", "make the report")
        (made,) = client.get("/api/artifacts").json()
        rename = f"/api/artifacts/{made['id']}/rename"
        assert client.post(rename, json={"name": "approved"}).status_code == 200
        after_rename = _outputs(client, "t_one")
        (workspace / "report.pptx").write_bytes(b"UNRELATED DRAFT")

        assert after_rename == _outputs(client, "t_one") == ["approved.pptx"]
        assert download("approved.pptx").content == b"x"
        assert download("report.pptx").status_code == 404
        opened = client.post("/api/threads/t_one/files/open", json={"path": "report.pptx"})
        assert opened.status_code == 404
        # A file browser shows what is there now, and the unrelated deck is nobody's artifact.
        assert download("report.pptx", current=True).content == b"UNRELATED DRAFT"
        assert [a["name"] for a in client.get("/api/artifacts").json()] == ["approved"]

        # Another conversation that opens the new file means that one.
        _run_turn(client, "t_two", "read the draft")
        assert download("report.pptx", "t_two").content == b"UNRELATED DRAFT"


def test_a_renamed_path_written_again_is_the_conversations_new_file_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    fake_model = FakeToolCallingChatModel(
        responses=[
            _made("page.html"),
            AIMessage(content="done"),
            AIMessage(content="", tool_calls=[_tool_call("r1", "Read", {"path": "page.html"})]),
            AIMessage(
                content="",
                tool_calls=[_tool_call("again", "Write", {"path": "page.html", "content": "new"})],
            ),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_one", "make a page")
        (made,) = client.get("/api/artifacts").json()
        client.post(f"/api/artifacts/{made['id']}/rename", json={"name": "approved"})
        (tmp_path / "workspace" / "page.html").write_text("theirs", encoding="utf-8")
        _run_turn(client, "t_one", "replace what is there now")
        old_path = client.get("/api/threads/t_one/files/download", params={"path": "page.html"})

        assert _outputs(client, "t_one") == ["page.html", "approved.html"]
        assert old_path.status_code == 200
        assert {a["name"] for a in client.get("/api/artifacts").json()} == {"page", "approved"}


def test_a_file_renamed_to_anothers_old_path_can_be_downloaded_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    first, second = (_tool_call(n, "Write", {"path": f"{n}.html", "content": n}) for n in "ab")
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[first, second]), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_one", "make two pages")
        ids = {a["name"]: a["id"] for a in client.get("/api/artifacts").json()}
        for name, new in (("b", "c"), ("a", "b")):
            renamed = client.post(f"/api/artifacts/{ids[name]}/rename", json={"name": new})
            assert renamed.status_code == 200
        url = "/api/threads/t_one/files/download"
        assert set(_outputs(client, "t_one")) == {"b.html", "c.html"}
        assert client.get(url, params={"path": "b.html"}).content == b"a"
        assert client.get(url, params={"path": "c.html"}).content == b"b"


def test_a_system_error_is_not_shown_to_the_page_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()

    def locked(*_: object) -> None:
        raise PermissionError(13, "denied", str(tmp_path / "workspace" / "report.pptx"))

    monkeypatch.setattr(artifact_routes, "rename_file", locked)
    fake_model = FakeToolCallingChatModel(responses=[_made("report.pptx"), *_DONE_TWICE])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_one", "make")
        artifact = client.get("/api/artifacts").json()[0]["id"]
        refused = client.post(f"/api/artifacts/{artifact}/rename", json={"name": "x"})

    assert refused.status_code == 409
    assert "report.pptx" not in refused.json()["error"] and "denied" not in refused.json()["error"]


def test_an_html_design_is_an_artifact_and_a_lone_svg_is_not_and_it_is_served_inside_a_sandbox_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    fake_model = FakeToolCallingChatModel(
        responses=[_made("icons.html", "mark.svg", "page.htm"), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_design", "design icons")
        items = {a["name"]: a for a in client.get("/api/artifacts").json()}
        assert {n: items[n]["kind"] for n in items} == {"icons": "design"}
        page = client.get(f"/api/artifacts/{items['icons']['id']}/content")
        assert page.status_code == 200
        assert page.headers["content-type"].startswith("text/html")
        assert page.headers["content-security-policy"].startswith("sandbox allow-scripts;")
        assert "default-src 'none'" in page.headers["content-security-policy"]
        by_path = client.get("/api/threads/t_design/design", params={"path": "icons.html"})
        assert by_path.status_code == 200
        outside = client.get("/api/threads/t_design/design", params={"path": "../x.html"})
        assert outside.status_code == 404


def test_a_page_marked_as_a_dashboard_is_one_and_is_served_with_its_data_and_d3_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "sales.dashboard" / "data").mkdir(parents=True)
    (workspace / "sales.dashboard" / "datasets.json").write_text(
        '{"datasets": {"q3": {"source": "q3.csv"}}, "figures": {}}', encoding="utf-8"
    )
    (workspace / "sales.dashboard" / "data" / "q3.json").write_text(
        '[{"region": "East", "sales": 515}]', encoding="utf-8"
    )
    page = (
        '<html><head><meta name="coscribe" content="dashboard">'
        '<script data-coscribe-lib="d3"></script></head><body></body></html>'
    )
    write = _tool_call("c0", "Write", {"path": "sales.html", "content": page})
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[write]), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_dash", "make a dashboard")
        (item,) = client.get("/api/artifacts").json()
        assert (item["name"], item["kind"]) == ("sales", "dashboard")
        served = client.get(f"/api/artifacts/{item['id']}/content")
        assert served.headers["content-security-policy"].startswith("sandbox allow-scripts;")
        body = served.text
        assert '"region": "East"' in body and "scaleLinear" in body
        assert "data-coscribe-lib" not in body
        # What shows where a figure came from comes last, after the page's own scripts.
        assert body.index("cs-why") > body.index("</head>")
        info = client.get("/api/threads/t_dash/dashboard", params={"path": "sales.html"}).json()
        assert info == {
            "datasets": [
                {"id": "q3", "title": "q3", "source": "q3.csv", "updated": None, "rows": 1}
            ],
            "error": None,
        }
        missing = client.get("/api/threads/t_dash/dashboard", params={"path": "nope.html"})
        assert missing.status_code == 404


def test_a_canvas_is_a_design_its_artboards_are_not_and_its_routes_place_them_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "ui.design").mkdir(parents=True)
    boards = [{"id": "home", "file": "home.html"}, {"id": "phone", "file": "phone.html"}]
    variables = [{"name": "--brand", "value": "#2557d6"}]
    canvas = json.dumps({"boards": boards, "variables": variables})
    home = "<html><head><style>:root{--brand:red}</style></head><p>home</p></html>"
    writes = [
        _tool_call("c0", "Write", {"path": "ui.design.json", "content": canvas}),
        _tool_call("c1", "Write", {"path": "ui.design/home.html", "content": home}),
        _tool_call("c2", "Write", {"path": "ui.design/phone.html", "content": "<p>phone</p>"}),
    ]
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=writes), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_canvas", "draw two screens")
        (item,) = client.get("/api/artifacts").json()
        assert (item["name"], item["kind"]) == ("ui", "design")
        # The card shows the first artboard.
        assert "home" in client.get(f"/api/artifacts/{item['id']}/content").text

        route = "/api/threads/t_canvas/canvas"
        got = client.get(route, params={"path": "ui.design.json"}).json()
        assert [b["path"] for b in got["boards"]] == ["ui.design/home.html", "ui.design/phone.html"]

        def fail_publish(*args: object) -> None:
            raise OSError("injected replace failure")

        def failed(url: str, payload: dict, target: Path) -> None:
            before = target.read_bytes()
            with monkeypatch.context() as patch:
                patch.setattr("coscribe.tools._file_locks.replace_with_retry", fail_publish)
                assert (
                    client.request(
                        "PUT" if url in {element, route} else "POST",
                        url,
                        json=payload,
                        params={"path": "ui.design.json"} if url == route else {},
                    ).status_code
                    == 409
                )
            assert target.read_bytes() == before

        element = route + "/element"
        second = client.get(route, params={"path": "ui.design.json"}).json()
        failed(route, {"revision": got["revision"], "notes": []}, workspace / "ui.design.json")
        moved = client.put(
            route,
            params={"path": "ui.design.json"},
            json={
                "revision": got["revision"],
                "boards": {"phone": {"x": 0, "y": 900}},
                "notes": [{"text": "bigger title"}],
            },
        ).json()
        assert (moved["boards"][1]["x"], moved["boards"][1]["y"]) == (0, 900)
        assert (
            client.put(
                route,
                params={"path": "ui.design.json"},
                json={"revision": second["revision"], "notes": []},
            ).status_code
            == 409
        )
        assert moved["notes"][0]["text"] == "bigger title"
        assert client.get(route, params={"path": "home.html"}).status_code == 404

        # The canvas's variables go last in each artboard's head, so they win over the page's.
        design = "/api/threads/t_canvas/design"
        page = client.get(design, params={"path": "ui.design/home.html"}).text
        assert (
            page.index("--brand:red") < page.index(":root{--brand:#2557d6}") < page.index("</head>")
        )
        client.put(
            route,
            params={"path": "ui.design.json"},
            json={"revision": moved["revision"], "variables": {"--brand": "#111"}},
        )
        page = client.get(design, params={"path": "ui.design/phone.html"}).text
        assert page.startswith("<style data-coscribe-variables>:root{--brand:#111}")
        dark = client.get(design, params={"path": "ui.design/phone.html", "scheme": "dark"})
        assert "setAttribute('data-theme','dark')" in dark.text
        bad = client.get(design, params={"path": "ui.design/phone.html", "scheme": "sepia"})
        assert bad.status_code == 422

        # The properties panel writes one element's change into the page; a stale pick is refused.
        element = "/api/threads/t_canvas/canvas/element"
        target = workspace / "ui.design/phone.html"
        edit = {
            "revision": hashlib.sha256(target.read_bytes()).hexdigest(),
            "page": "ui.design/phone.html",
            "element": "0",
            "tag": "p",
            "style": {"color": "red"},
        }
        failed(element, edit, target)
        assert client.put(element, json=edit).json() == {"ok": True}
        assert (
            workspace / "ui.design" / "phone.html"
        ).read_text() == '<p style="color: red">phone</p>'
        stale = client.put(element, json={**edit, "style": {"color": "blue"}})
        assert stale.status_code == 409 and "pick it again" in stale.json()["error"]
        assert client.put(element, json={**edit, "page": "nope.html"}).status_code == 404
        # Undo puts the page back once; a second undo has nothing left.
        undo = "/api/threads/t_canvas/canvas/element/undo"
        phone = {"page": "ui.design/phone.html"}
        steps = "/api/threads/t_canvas/canvas/element/steps"

        def step_version() -> dict:
            return {**phone, "revision": client.get(steps, params=phone).json()["revision"]}

        request = step_version()
        failed(undo, request, target)
        assert client.post(undo, json=request).json() == {"ok": True, "undo": 0, "redo": 1}
        assert (workspace / "ui.design" / "phone.html").read_text() == "<p>phone</p>"
        assert client.post(undo, json=request).status_code == 409
        redo = "/api/threads/t_canvas/canvas/element/redo"
        assert client.post(redo, json=request).status_code == 409
        failed(redo, step_version(), target)
        assert client.post(redo, json=step_version()).json() == {"ok": True, "undo": 1, "redo": 0}
        assert "color: red" in (workspace / "ui.design" / "phone.html").read_text()

        # Any other refusal says so in a fixed text, not the exception's.
        edit["revision"] = hashlib.sha256(target.read_bytes()).hexdigest()
        refused = client.put(element, json={**edit, "style": {"color": "red; display: none"}})
        assert refused.status_code == 422
        assert refused.json() == {"error": "The panel cannot write that change into this page"}

        renamed = client.post(f"/api/artifacts/{item['id']}/rename", json={"name": "app"}).json()
        assert renamed["name"] == "app"
        assert (workspace / "app.design.json").is_file()
        assert (workspace / "app.design" / "home.html").is_file()


def test_an_artboard_is_exported_through_the_route_with_fixed_texts_when_it_cannot_be_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.conversation import NoBrowser, NotSquare
    from coscribe.web.routes import design as design_routes

    workspace = tmp_path / "workspace"
    canvas = json.dumps({"boards": [{"id": "mark", "file": "mark.html"}]})
    writes = [
        _tool_call("c0", "Write", {"path": "logo.design.json", "content": canvas}),
        _tool_call("c1", "Write", {"path": "logo.design/mark.html", "content": "<p>m</p>"}),
    ]
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=writes), AIMessage(content="done")]
    )
    asked: list[tuple[str, str, str | None]] = []

    def drawn(page: Path, kind: str, scheme: str | None) -> bytes:
        asked.append((page.name, kind, scheme))
        if kind == "ico":
            raise NotSquare("An icon is made from a square artboard: 1280x800")
        return b"\x89PNG fake"

    monkeypatch.setattr(design_routes, "export_board", drawn)
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_export", "a logo")
        route = "/api/threads/t_export/canvas/export"
        got = client.post(route, json={"page": "logo.design/mark.html", "scheme": "dark"})
        assert (got.status_code, got.headers["content-type"]) == (200, "image/png")
        assert got.content == b"\x89PNG fake"
        refused = client.post(route, json={"page": "logo.design/mark.html", "kind": "ico"})
        assert refused.json() == {"error": "An icon is made from a square artboard"}

        def no_browser(*_: object) -> bytes:
            raise NoBrowser("No Edge or Chrome on this computer to draw the page with")

        monkeypatch.setattr(design_routes, "export_board", no_browser)
        missing = client.post(route, json={"page": "logo.design/mark.html"})
        assert missing.json()["error"].startswith("No Edge or Chrome")
        assert client.post(route, json={"page": "logo.design/gone.html"}).status_code == 404
    assert asked == [("mark.html", "png", "dark"), ("mark.html", "ico", None)]
    assert (workspace / "logo.design" / "mark.html").is_file()


def test_design_revision_tracks_the_served_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    folder = root / "sample.dashboard" / "data"
    folder.mkdir(parents=True)
    (root / "sample.html").write_text('<meta name="coscribe" content="dashboard"><h1>Sales</h1>')
    (folder.parent / "datasets.json").write_text('{"datasets":{"q3":{"title":"Q3 sales"}}}')
    data = folder / "q3.json"
    data.write_text('[{"amount":1520}]')
    (root / "board.design.json").write_text('{"boards":[{"id":"home","file":"home.html"}]}')
    board = root / "board.design"
    board.mkdir()
    (board / "home.html").write_text('<img src="logo.svg">')
    logo = board / "logo.svg"
    logo.write_text("<svg/>")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        route = "/api/threads/t_design/design"

        def revision(path: str) -> str:
            result = client.get(route, params={"path": path, "revision_only": True})
            assert result.status_code == 200
            return result.json()["revision"]

        page = revision("sample.html")
        home = revision("board.design/home.html")
        (folder / "unused.json").write_text("[]")
        data.write_text('[{"amount":1520}]')
        assert revision("sample.html") == page
        data.write_text('[{"amount":2710}]')
        assert revision("sample.html") != page
        assert revision("board.design/home.html") == home
        logo.write_text('<svg width="20"/>')
        assert revision("board.design/home.html") != home
        outside = client.get(route, params={"path": "../x.html", "revision_only": True})
        assert outside.status_code == 404


@pytest.mark.parametrize("damage", ["missing", "truncated"])
def test_one_damaged_chat_does_not_hide_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    (tmp_path / "workspace").mkdir()
    model = FakeToolCallingChatModel(
        responses=[AIMessage(content="ok"), _made("deck.pptx"), *_DONE_TWICE]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        _run_turn(client, "bad", "hello", accept_edits=False)
        _run_turn(client, "good", "make slides")
    path = next((tmp_path / "state" / "chats").glob("bad-*.jsonl"))
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(path.read_bytes()[:-5])

    with _client_lg(tmp_path, monkeypatch, model) as client:
        listed = {t["thread_id"]: t for t in client.get("/api/threads").json()}
        assert listed.keys() == {"bad", "good"}
        assert listed["good"]["message_count"] > 0
        assert listed["bad"]["message_count"] == 0
        assert "make slides" in client.get("/api/threads/good/export").text
        assert {a["name"] for a in client.get("/api/artifacts").json()} == {"deck"}
        failed = client.get("/api/threads/bad/export")
        assert failed.status_code == 503
        with client.websocket_connect("/ws/bad") as ws:
            event = ws.receive_json()
            if event["type"] == "state":
                event = ws.receive_json()
            assert event == {"type": "error", "message": failed.json()["error"]}
            assert "message file" in event["message"] and str(tmp_path) not in event["message"]
        assert client.delete("/api/threads/bad").status_code == 200
        assert [t["thread_id"] for t in client.get("/api/threads").json()] == ["good"]


@pytest.mark.parametrize("use_default", [False, True])
def test_recovery_uses_only_the_original_workspace_after_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, use_default: bool
) -> None:
    from unittest.mock import patch

    from coscribe.conversation import ArtifactRegistry
    from coscribe.conversation.artifact_tools import build_artifact_tools
    from coscribe.runtime import DEFAULT_ENVIRONMENT, Environments
    from coscribe.tools import WorkspaceScope
    from tests.environment_helpers import in_environment

    from .helpers import _settings

    settings = _settings(tmp_path)
    settings.workspace_root.mkdir()
    state = settings.state_dir
    envs = Environments(state)
    root, workspace = settings.workspace_root, DEFAULT_ENVIRONMENT
    if not use_default:
        root = tmp_path / "example"
        root.mkdir()
        workspace = in_environment(state, "sample", folders=[str(root)])
    similar = root.with_name(root.name + "-copy")
    similar.mkdir()
    model = FakeToolCallingChatModel(responses=[_made("cover.html", "deck.pptx"), *_DONE_TWICE])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        _run_turn(client, "sample", "make examples")
        listed = {a["name"]: a["id"] for a in client.get("/api/artifacts").json()}
        assert set(listed) == {"cover", "deck"}
        assert client.delete("/api/threads/sample").status_code == 200
        assert "sample" not in envs.assignments()
        registry = ArtifactRegistry(state)
        for entry in registry.entries():
            assert entry["owner"] == {"retained": workspace}
            assert entry["folders"] == [str(root)]

    model = FakeToolCallingChatModel(responses=[AIMessage(content="done")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        page = f"/api/artifacts/{listed['cover']}"
        deck = f"/api/artifacts/{listed['deck']}"
        tool = build_artifact_tools(settings, lambda: WorkspaceScope(settings.workspace_root))[0]
        other = envs.create({"name": "Other", "folders": [str(root)]}, set())
        envs.assign("sample", other["id"])
        _run_turn(client, "sample", "hello", accept_edits=False)

        def unavailable() -> None:
            before = envs.assignments()
            with (
                patch.object(artifact_routes, "describe_artifact", return_value=None) as read,
                patch.object(artifact_routes, "slide_svg") as render,
                patch("coscribe.conversation.artifact_tools.describe_artifact") as model_read,
            ):
                assert client.get("/api/artifacts").json() == []
                assert client.post(page + "/open").status_code == 404
                assert client.get(page + "/content").status_code == 404
                assert client.get(deck + "/thumbnail").status_code == 404
                assert tool() == []
                read.assert_not_called()
                model_read.assert_not_called()
                render.assert_not_called()
            assert envs.assignments() == before

        envs.update(workspace, {"folders": [str(similar)]}, set())
        unavailable()
        envs.update(workspace, {"folders": [] if use_default else [str(root)]}, set())
        assert {a["name"]: a["id"] for a in client.get("/api/artifacts").json()} == listed
        assert {item["name"] for item in tool()} == {"cover", "deck"}
        opened = client.post(page + "/open").json()
        assert opened["thread_id"] not in ("sample", "") and opened["path"] == "cover.html"
        assert envs.environment_of(opened["thread_id"]) == workspace
        assert client.get(page + "/content").status_code == 200
        with patch.object(artifact_routes, "slide_svg", return_value="<svg/>") as draw:
            assert client.get(deck + "/thumbnail").status_code == 200
            draw.assert_called_once_with(root / "deck.pptx", 0, root)
        if not use_default:
            envs.delete(workspace)
            unavailable()
        assert (root / "cover.html").is_file() and (root / "deck.pptx").is_file()


def test_only_successful_deletion_transfers_the_matching_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import patch

    from coscribe.conversation import ArtifactRegistry
    from coscribe.runtime_lg.chat_store import ChatSaver

    root = tmp_path / "workspace"
    root.mkdir()
    registry = ArtifactRegistry(tmp_path / "state")
    model = FakeToolCallingChatModel(responses=[_made("note.html"), *_DONE_TWICE, AIMessage("ok")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        _run_turn(client, "chat", "make a note")
        (listed,) = client.get("/api/artifacts").json()
        (before,) = registry.entries()
        assert before["owner"] == registry.producer("chat")
        with patch.object(ChatSaver, "adelete_thread", side_effect=OSError("not deleted")):
            with pytest.raises(OSError, match="not deleted"):
                client.delete("/api/threads/chat")
        assert registry.entries() == [before]
        with patch.object(ChatSaver, "adelete_thread", return_value=None):
            client.delete("/api/threads/chat")
        assert registry.entries() == [before]
        assert client.delete("/api/threads/chat").status_code == 200
        (retained,) = registry.entries()
        assert client.delete("/api/threads/chat").status_code == 404
        assert registry.entries() == [retained]
        _run_turn(client, "chat", "hello", accept_edits=False)
        assert registry.producer("chat") != before["owner"]
        registry.update(before["id"], owner=before["owner"])
        with patch.object(artifact_routes, "describe_artifact", return_value=None) as read:
            assert client.post(f"/api/artifacts/{listed['id']}/open").status_code == 404
            read.assert_not_called()
        assert client.delete("/api/threads/chat").status_code == 200
        assert registry.entries() == [before]
        assert (root / "note.html").is_file()


def test_unknown_or_incomplete_registration_is_withheld_before_description(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import patch

    from coscribe.conversation import ArtifactRegistry

    root = tmp_path / "workspace"
    root.mkdir()
    registry = ArtifactRegistry(tmp_path / "state")
    registry.adopt([str(root / "example.pptx")], [str(root)], "unknown")
    (entry,) = registry.entries()
    route = f"/api/artifacts/{entry['id']}"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        with patch.object(artifact_routes, "describe_artifact", return_value=None) as read:
            for owner in [
                None,
                {},
                {"retained": []},
                {"retained": "missing"},
                {"workspace": "default"},
                {"generation": "", "workspace": "default"},
            ]:
                registry.update(entry["id"], owner=owner)
                assert client.get("/api/artifacts").json() == []
                assert client.post(route + "/open").status_code == 404
                assert client.get(route + "/thumbnail").status_code == 404
            read.assert_not_called()


def test_retained_extra_folder_needs_a_current_pick_and_grant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import patch

    from coscribe.conversation import ArtifactRegistry
    from coscribe.runtime import Environments
    from tests.environment_helpers import in_environment

    root, extra = tmp_path / "workspace", tmp_path / "extra"
    root.mkdir()
    extra.mkdir()
    (root / "example.html").write_text("different", encoding="utf-8")
    source = extra / "example.html"
    state = tmp_path / "state"
    envs = Environments(state)
    folders = [str(root), str(extra)]
    workspace = in_environment(state, "chat", folders=folders)
    model = FakeToolCallingChatModel(responses=[_made(str(source)), *_DONE_TWICE])
    with _client_lg(tmp_path, monkeypatch, model, extra_writable_dirs=[extra]) as client:
        _run_turn(client, "chat", "make a design")
        (item,) = client.get("/api/artifacts").json()
        assert item["location"] == str(source)
        assert client.delete("/api/threads/chat").status_code == 200
        (saved,) = ArtifactRegistry(state).entries()
        assert saved["folders"] == [str(root)]
        assert saved["owner"] == {"retained": workspace}
    route = f"/api/artifacts/{item['id']}"
    empty = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, empty) as client:
        with patch.object(artifact_routes, "describe_artifact", return_value=None) as read:
            assert client.get("/api/artifacts").json() == []
            assert client.post(route + "/open").status_code == 404
            read.assert_not_called()
    with _client_lg(tmp_path, monkeypatch, empty, extra_readable_dirs=[extra]) as client:
        opened = client.post(route + "/open").json()
        assert opened["path"] == str(source)
        assert envs.environment_of(opened["thread_id"]) == workspace
        envs.update(workspace, {"folders": [str(root)]}, set())
        with patch.object(artifact_routes, "describe_artifact", return_value=None) as read:
            assert client.get(route + "/content").status_code == 404
            read.assert_not_called()
        envs.update(workspace, {"folders": folders}, set())
        assert client.get(route + "/content").status_code == 200
    assert source.is_file() and (root / "example.html").is_file()


def test_workspace_only_artifact_follows_the_current_pick_after_chat_deletion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import patch

    from coscribe.conversation import ArtifactRegistry
    from coscribe.conversation.artifact_tools import build_artifact_tools
    from coscribe.runtime import Environments
    from coscribe.web.thread_files import ThreadFiles

    from .helpers import _settings
    from .test_thread_folders import _environment, _switch

    monkeypatch.chdir(tmp_path)
    settings = _settings(tmp_path)
    root, extra = settings.workspace_root, tmp_path / "Reports, quarterly"
    root.mkdir()
    extra.mkdir()
    source = extra / "example.html"
    workspaces = Environments(settings.state_dir)
    files = ThreadFiles(settings)
    model = FakeToolCallingChatModel(responses=[_made(str(source)), *_DONE_TWICE])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        workspace = _environment(client, "Reports", root, extra)
        with client.websocket_connect("/ws/producer") as ws:
            ws.receive_json()
            ws.receive_json()
            assert _switch(ws, workspace)["environment"] == workspace
        _run_turn(client, "producer", "make a design")
        assert files.workspace_scope("producer").resolve(str(source), write=True) == source
        assert settings.allowed_access(extra) is None
        digest = hashlib.sha256(source.read_bytes()).digest()
        listed = client.get("/api/artifacts").json()
        registry = ArtifactRegistry(settings.state_dir)
        (entry,) = registry.entries()
        assert entry["owner"] == registry.producer("producer")
        route = f"/api/artifacts/{entry['id']}"
        tool = build_artifact_tools(settings, lambda: files.workspace_scope("producer"))[0]
        active = (len(listed), len(tool()), client.post(route + "/open").json())
        assert client.delete("/api/threads/producer").status_code == 200

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        workspaces.assign("viewer", workspace)
        tool = build_artifact_tools(settings, lambda: files.workspace_scope("viewer"))[0]
        retained = client.get("/api/artifacts").json()
        modeled = tool()
        opened = client.post(route + "/open")
        assert active == (1, 1, {"thread_id": "producer", "path": str(source)})
        assert retained == listed and retained[0]["location"] == str(source)
        assert modeled[0]["readable"] and modeled[0]["path"] == str(source)
        assert opened.status_code == 200 and opened.json()["path"] == str(source)
        assert workspaces.environment_of(opened.json()["thread_id"]) == workspace
        update = f"/api/environments/{workspace}"
        assert client.put(update, json={"folders": [str(root)]}).is_success
        with (
            patch.object(artifact_routes, "describe_artifact", return_value=None) as read,
            patch("coscribe.conversation.artifact_tools.describe_artifact") as model_read,
        ):
            assert client.get("/api/artifacts").json() == [] and tool() == []
            assert client.post(route + "/open").status_code == 404
            read.assert_not_called()
            model_read.assert_not_called()
        assert client.put(update, json={"folders": [str(root), str(extra)]}).is_success
        assert client.get("/api/artifacts").json() == listed
        assert hashlib.sha256(source.read_bytes()).digest() == digest
