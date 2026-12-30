"""A workspace's deny and ask rules on `Read` hold in every file tool that opens a file, in a
conversation, a sub-agent and a workflow (decision 0106)."""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from langchain_core.messages import AIMessage
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from coscribe.conversation import WorkspacePermissions, page_tools
from coscribe.tools import WorkspaceScope

from ..test_pdf_edit import _pdf
from .helpers import _receive_until, _tool_call
from .test_workflow_rules import Place, _run, _settled

MARK = "MARKER"
RULES = ["Read(**/*.env)", "Read(private/**)"]
ENV, DOC, XLS, PPT, PDF, PNG = (
    f"private/{name}" for name in ("a.env", "a.docx", "a.xlsx", "a.pptx", "a.pdf", "a.png")
)
Call = tuple[str, dict[str, Any]]


@pytest.fixture
def place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Place:
    place = Place(tmp_path, monkeypatch)
    ws = place.workspace
    (ws / "private").mkdir()
    (ws / ENV).write_text(f"KEY={MARK}\n", encoding="utf-8")
    (ws / "open.txt").write_text(f"open {MARK}\n", encoding="utf-8")
    doc = Document()
    doc.add_paragraph(MARK)
    doc.save(str(ws / DOC))
    doc.save(str(ws / "open.docx"))
    book = Workbook()
    for row in (["Name", "N"], [MARK, 1], ["b", 2], ["c", 3]):
        book.active.append(row)
    book.save(ws / XLS)
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = MARK
    deck.save(str(ws / PPT))
    _pdf(ws / PDF, [MARK])
    Image.new("RGB", (30, 20), "red").save(ws / PNG)
    slides = ws / "slides"
    slides.mkdir()
    (slides / "1.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">'
        '<image href="../private/a.png" x="0" y="0" width="300" height="200"/></svg>',
        encoding="utf-8",
    )
    return place


def _calls(*calls: Call) -> AIMessage:
    named = [_tool_call(f"{name}{i}", name, args) for i, (name, args) in enumerate(calls)]
    return AIMessage(content="", tool_calls=named)


def _say(ws: Any, text: str, answer: bool = False) -> tuple[list[str], list[dict[str, Any]]]:
    """What the turn's tools returned, and the cards it showed, each answered with `answer`."""
    results, asked = [], []
    ws.send_json({"type": "user_message", "text": text})
    while (event := ws.receive_json())["type"] != "tasks_changed":
        assert event["type"] != "error", event
        if event["type"] == "tool_result":
            results.append(json.dumps(event["result"], ensure_ascii=False, default=str))
        elif event["type"] == "approval_required":
            asked.append(event)
            ws.send_json({"type": "approval_response", "id": event["id"], "approved": answer})
    return results, asked


def _files(place: Place) -> dict[str, bytes]:
    root = place.workspace
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and ".coscribe" not in path.parts
    }


CHART = {
    "path": XLS, "sheet": "Sheet", "kind": "bar", "title": "t",
    "label_range": "A2:A4", "series_ranges": ["B1:B4"],
}  # fmt: skip
NAMES_THE_FILE: list[Call] = [
    ("Read", {"path": ENV}),
    ("Read", {"path": f"./private/../{ENV}"}),
    ("Read", {"path": DOC}),
    ("Read", {"path": XLS}),
    ("Read", {"path": PPT}),
    ("Read", {"path": PDF}),
    ("UseTool", {"name": "Read", "arguments": {"path": ENV}}),
    ("Grep", {"query": "KEY", "path": "private"}),
    ("Glob", {"path": "private"}),
    ("FileInfo", {"path": ENV}),
    ("SendUserFile", {"paths": [ENV]}),
    ("CopyFile", {"source": ENV, "destination": "copy.txt"}),
    ("MoveFile", {"source": ENV, "destination": "moved.txt"}),
    ("MoveFile", {"source": "private", "destination": "moved"}),
    ("Edit", {"path": ENV, "old_text": "KEY", "new_text": "K"}),
    ("ConvertFile", {"path": DOC, "to_format": "pdf", "output_path": "out.pdf"}),
    ("EditPdf", {"path": PDF, "ops": [{"op": "rotate", "pages": "1"}], "save_as": "out.pdf"}),
    ("WriteDocument", {"path": "new.docx", "content": "x", "template_path": DOC}),
    ("EmbedDocumentFile", {"path": "open.docx", "file_path": XLS}),
    ("CompareDocuments", {"before": "open.docx", "after": DOC}),
    ("CheckDocument", {"path": DOC}),
    ("ReadDocumentReview", {"path": DOC}),
    ("ListShapes", {"path": PPT, "slide": 1}),
    ("ReadSlideXml", {"path": PPT, "slide": 1, "shape_index": "0"}),
    ("PreviewSlides", {"path": PPT}),
    ("ShowSpreadsheetChart", CHART),
    ("ViewImage", {"path": PNG}),
    ("MeasurePicture", {"image_path": PNG, "page_width": 10, "page_height": 5}),
]
FINDS_IT: list[Call] = [
    ("Grep", {"query": "KEY"}),
    ("Grep", {"query": "KEY", "output_mode": "count"}),
    ("Glob", {"pattern": "**/*.env"}),
    ("BuildPresentation", {"pages_dir": "slides", "path": "deck.pptx"}),
]


@pytest.mark.parametrize("call", NAMES_THE_FILE + FINDS_IT, ids=lambda c: f"{c[0]}-{len(str(c))}")
@pytest.mark.parametrize("verdict", ["deny", "ask"])
def test_a_rule_on_reading_holds_in_every_file_tool(place: Place, call: Call, verdict: str) -> None:
    """Bypass mode, so only the rule is left to hold it; the person answers a card with No."""
    place.rules(**{verdict: RULES})
    place.model.responses = [_calls(call), AIMessage(content="ok")]
    before = _files(place)
    with place.open() as client, client.websocket_connect("/ws/t1") as ws:
        _receive_until(ws, "history")
        ws.send_json({"type": "user_message", "text": "/bypass"})
        _receive_until(ws, "state")
        results, asked = _say(ws, "go")

    told = "\n".join(str(m.content) for m in place.model.received[-1] if m.type == "tool")
    assert MARK not in told and ENV not in "".join(results)
    assert _files(place) == before
    by_name = call in NAMES_THE_FILE
    assert bool(asked) == (by_name and verdict == "ask")
    if by_name and verdict == "deny":
        assert "The workspace's settings deny this (Read(" in told
    if asked:
        assert (
            asked[0]["asked_because"] == "workspace_rule" and "Read(" in asked[0]["reviewer_note"]
        )


def test_a_yes_counts_for_the_file_until_the_turn_ends(place: Place) -> None:
    place.rules(ask=RULES)
    read, find = _calls(("Read", {"path": ENV})), _calls(("Grep", {"query": "KEY"}))
    ok = AIMessage(content="ok")
    place.model.responses = [read, read, find, ok, find, read, ok]
    with place.open() as client, client.websocket_connect("/ws/t1") as ws:
        _receive_until(ws, "history")
        first, asked = _say(ws, "go", answer=True)
        later, asked_again = _say(ws, "again")
    assert len(asked) == 1 and len(asked_again) == 1
    assert all(MARK in result for result in first) and MARK not in "".join(later)
    assert ("Read", "approve", "human") in place.audited()


def test_a_yes_still_counts_when_the_turn_goes_on_after_a_reconnect(place: Place) -> None:
    place.rules(ask=RULES)
    read, other = _calls(("Read", {"path": ENV})), _calls(("Read", {"path": XLS}))
    place.model.responses = [read, other, read, AIMessage(content="ok")]
    with place.open() as client:
        with client.websocket_connect("/ws/t1") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "go"})
            card = _receive_until(ws, "approval_required")[-1]
            ws.send_json({"type": "approval_response", "id": card["id"], "approved": True})
            _receive_until(ws, "approval_required")
        with client.websocket_connect("/ws/t1") as ws:
            card = _receive_until(ws, "approval_required")[-1]
            ws.send_json({"type": "approval_response", "id": card["id"], "approved": True})
            seen, results = ws.receive_json(), []
            while seen["type"] not in ("approval_required", "tasks_changed"):
                results += [str(seen["result"])] if seen["type"] == "tool_result" else []
                seen = ws.receive_json()
    assert seen["type"] == "tasks_changed" and MARK in results[-1]


@pytest.mark.parametrize(
    "call",
    [
        ("Read", {"path": "open.txt"}),
        ("Grep", {"query": "open"}),
        ("Write", {"path": "private/new.txt", "content": MARK}),
        ("WriteDocument", {"path": "private/new.docx", "content": MARK}),
        ("WritePdf", {"path": "private/new.pdf", "content": MARK}),
        ("WriteCells", {"path": "private/new.xlsx", "blocks": [{"sheet": "S", "rows": [[MARK]]}]}),
        ("WritePresentation", {"path": "private/new.pptx", "content": f"# {MARK}"}),
        ("CopyFile", {"source": "open.txt", "destination": "private/new.txt"}),
    ],
    ids=lambda c: str(c[0]),
)
def test_other_files_and_new_ones_are_as_before(place: Place, call: Call) -> None:
    place.rules(deny=RULES)
    place.model.responses = [_calls(call), AIMessage(content="ok")]
    with place.open() as client, client.websocket_connect("/ws/t1") as ws:
        _receive_until(ws, "history")
        ws.send_json({"type": "user_message", "text": "/bypass"})
        _receive_until(ws, "state")
        _say(ws, "go")
        told = str(place.model.received[-1][-1].content)
    assert "The workspace's settings" not in told.replace("The workspace's settings keep", "")
    made = str(call[1].get("destination") or call[1].get("path") or "open.txt")
    assert (place.workspace / made).is_file()


def test_a_deck_is_built_beside_a_file_its_pages_do_not_name(place: Place) -> None:
    place.rules(deny=RULES)
    slides = place.workspace / "slides"
    (slides / "notes.env").write_text("KEY=1", encoding="utf-8")
    page = slides / "1.svg"
    drawn = page.read_text(encoding="utf-8").replace("../private/a.png", "../open.png")
    text = '<text x="80" y="500" font-size="30">"notes.env"</text></svg>'
    page.write_text(drawn.replace("</svg>", text), encoding="utf-8")
    Image.new("RGB", (30, 20), "red").save(place.workspace / "open.png")
    build = ("BuildPresentation", {"pages_dir": "slides", "path": "deck.pptx"})
    place.model.responses = [_calls(build), AIMessage(content="ok")]
    with place.open() as client, client.websocket_connect("/ws/t1") as ws:
        _receive_until(ws, "history")
        _say(ws, "go", answer=True)
    assert (place.workspace / "deck.pptx").is_file(), place.model.received[-1][-1].content


@pytest.mark.parametrize(
    "image",
    [
        '<image href="art/{name}" {box}/>',
        '<image href="art/{escaped}" {box}/>',
        '<image href="art/{quoted}" {box}/>',
        '<image data-note="a > b" src="x" href="art/{name}" {box}/>',
        '<image xmlns:link="http://www.w3.org/1999/xlink" link:href="art/{name}" {box}/>',
        "<image href = '../slides/art/{name}' {box}></image>",
        '<img src="art/{name}" alt="x" style="{css}"/>',
        '<img alt="a > b" style="{css}" src="art/{name}"/>',
    ],
)
@pytest.mark.parametrize("verdict", ["deny", "ask"])
def test_a_deck_is_not_built_with_a_picture_a_rule_names(
    place: Place, image: str, verdict: str
) -> None:
    slides, rule = place.workspace / "slides", "Read(slides/art/**)"
    (slides / "art").mkdir()
    for name in ("a.png", "R&D plan.png"):
        Image.new("RGB", (30, 20), "red").save(slides / "art" / name)
    drawn = image.format(
        name="a.png",
        escaped="R&amp;D plan.png",
        quoted="R%26D%20plan.png",
        box='x="0" y="0" width="300" height="200"',
        css="left:0px;top:0px;width:300px;height:200px",
    )
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">{}</svg>'
    if image.startswith("<img"):
        (slides / "1.svg").unlink()
        page, body = "1.html", f"<section>{drawn}</section>"
    else:
        page, body = "1.svg", svg.format(drawn)
    (slides / page).write_text(body, encoding="utf-8")
    build = ("BuildPresentation", {"pages_dir": "slides", "path": "deck.pptx"})
    again = AIMessage(content="", tool_calls=[_tool_call("again", *build)])
    place.model.responses = [_calls(build), AIMessage(content="ok"), again, AIMessage(content="ok")]
    deck = place.workspace / "deck.pptx"
    with place.open() as client, client.websocket_connect("/ws/t1") as ws:
        _receive_until(ws, "history")
        _say(ws, "go", answer=True)
        shapes = [s for slide in Presentation(str(deck)).slides for s in slide.shapes]
        assert [s for s in shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
        deck.unlink()
        place.rules(**{verdict: [rule]})
        _say(ws, "again", answer=True)
    assert not deck.exists() and rule in str(place.model.received[-1][-1].content)


def test_a_folder_is_not_walked_to_look_at_the_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = {"permissions": {"deny": ["Read(**/*.env)"]}}
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.env").write_text("KEY=1", encoding="utf-8")
    rules = WorkspacePermissions(settings, tmp_path)
    assert rules.reading("a", inside=True) == ("deny", "Read(**/*.env)")
    monkeypatch.setattr(os, "walk", lambda *_: pytest.fail("walked the folder"))
    assert rules.reading("a") is None


@pytest.mark.parametrize("verdict", ["deny", "ask"])
def test_a_preview_is_kept_back_with_the_file_it_was_drawn_from(place: Place, verdict: str) -> None:
    model = place.model
    model.profile = {"image_inputs": True}
    model.responses = [_calls(("WritePdf", {"path": "private/new.pdf", "content": MARK}))]
    model.responses += [AIMessage(content="ok")]
    with place.open() as client, client.websocket_connect("/ws/t1") as ws:
        _receive_until(ws, "history")
        (made,), _ = _say(ws, "write it", answer=True)
        name = json.loads(made)["preview_path"]
        review = {"original_request": "x", "summary_of_work": "x", "preview_name": name}

        def pictures() -> tuple[int, str]:
            look, ask = ("ViewImage", {"path": name}), ("ReviewWork", {**review, "file_path": ""})
            model.responses += [_calls(look), AIMessage(content="ok"), _calls(ask)]
            model.responses += [AIMessage(content="ok"), AIMessage(content="ok")]
            model.received.clear()
            results = _say(ws, "look")[0] + _say(ws, "review")[0]
            shown = [m for m in model.received if "data:image" in str(m[-1].content)]
            return len(shown), "".join(results)

        assert pictures()[0] == 2
        place.rules(**{verdict: RULES})
        shown, said = pictures()
    assert shown == 0 and said.count("settings") == 2


def test_looking_at_a_design_checks_the_parts_and_pictures_it_places(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held: list[str] = []
    with WorkspaceScope.reading_under(lambda path, _file: held.append(Path(path).name)):
        scope = WorkspaceScope(tmp_path)
    folder = tmp_path / "shop.design"
    folder.mkdir()
    board = {"id": "home", "file": "home.html", "width": 300, "height": 200}
    (tmp_path / "shop.design.json").write_text(json.dumps({"boards": [board]}), encoding="utf-8")
    (folder / "head.part.html").write_text('<img src="logo.png">', encoding="utf-8")
    for name in ("logo.png", "a.png", "said.png", "next.html"):
        (folder / name).write_bytes(b"x")
    page = folder / "home.html"
    page.write_text(
        '<coscribe-part name="head"></coscribe-part><img alt="" src="a.png"><p>"said.png"</p>'
        '<a class="go" href="next.html">Next</a>',
        encoding="utf-8",
    )
    monkeypatch.setattr(page_tools, "shoot_page", lambda *_, **__: pytest.skip("no browser here"))
    look = next(t for t in page_tools.build_page_tools(lambda: scope) if t.__name__ == "ViewPage")
    with contextlib.suppress(pytest.skip.Exception):
        look("shop.design.json")
    assert set(held) == {"shop.design.json", "home.html", "head.part.html", "logo.png", "a.png"}
    held.clear()
    alone = tmp_path / "alone.html"  # a page of its own is drawn without its pictures
    alone.write_text(page.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "a.png").write_bytes(b"x")
    with contextlib.suppress(pytest.skip.Exception):
        look("alone.html")
    assert set(held) == {"alone.html"}


def test_looking_at_a_dashboard_checks_the_data_it_is_drawn_from(tmp_path: Path) -> None:
    held: list[str] = []

    def check(path: str, _file: Path) -> None:
        held.append(Path(path).name)
        if path.endswith("sales.json"):
            raise WorkspaceScope.HeldByRule("held")

    with WorkspaceScope.reading_under(check):
        scope = WorkspaceScope(tmp_path)
    folder = tmp_path / "sales.dashboard"
    (folder / "data").mkdir(parents=True)
    (folder / "datasets.json").write_text('{"datasets": {"sales": {}}}', encoding="utf-8")
    for name in ("sales", "unused"):
        (folder / "data" / f"{name}.json").write_text("[]", encoding="utf-8")
    page = tmp_path / "sales.html"
    page.write_text('<meta name="coscribe" content="dashboard"><p></p>', encoding="utf-8")
    look = next(t for t in page_tools.build_page_tools(lambda: scope) if t.__name__ == "ViewPage")
    with pytest.raises(PermissionError, match="held"):
        look("sales.html")
    assert held[-2:] == ["datasets.json", "sales.json"] and "unused.json" not in held


def test_an_attached_file_is_held_too_and_the_person_still_opens_it(place: Place) -> None:
    place.rules(deny=RULES)
    with place.open() as client:
        upload = {"file": ("mine.env", f"KEY={MARK}".encode())}
        path = client.post("/api/upload", data={"thread_id": "t1"}, files=upload).json()["path"]
        place.model.responses = [_calls(("Read", {"path": path})), AIMessage(content="ok")]
        with client.websocket_connect("/ws/t1") as ws:
            _receive_until(ws, "history")
            results, _ = _say(ws, "read it")
        shown = client.get("/api/threads/t1/open-file", params={"path": ENV})
    assert MARK not in results[0]
    assert shown.status_code == 200


def test_a_rule_accepted_while_a_conversation_is_open_holds_in_its_next_turn(place: Place) -> None:
    read = _calls(("Read", {"path": ENV}))
    place.model.responses = [read, AIMessage(content="ok")] * 2
    with place.open() as client, client.websocket_connect("/ws/t1") as ws:
        _receive_until(ws, "history")
        before, _ = _say(ws, "go")
        place.rules(ask=RULES)
        after, asked = _say(ws, "again")
    assert MARK in before[0] and len(asked) == 1 and MARK not in "".join(after)


def test_a_sub_agent_meets_the_rule(place: Place) -> None:
    place.rules(deny=RULES)
    agent = ("Agent", {"description": "d", "prompt": "read it", "tool_names": "Read"})
    read = _calls(("Read", {"path": ENV}))
    place.model.responses = [_calls(agent), read, AIMessage(content="no"), AIMessage(content="ok")]
    with place.open() as client, client.websocket_connect("/ws/t1") as ws:
        _receive_until(ws, "history")
        _say(ws, "go")
    told = [str(m.content) for call in place.model.received for m in call if m.type == "tool"]
    assert any("deny this (Read(**/*.env))" in text for text in told)
    assert not any(MARK in text for text in told)


READ_STEP = {"id": "s", "kind": "tool", "title": "S", "tool": "Read", "args": {"path": ENV}}
AGENT_STEP = {"id": "s", "kind": "agent", "title": "S", "goal": "read it", "tools": ["Read"]}


@pytest.mark.parametrize("step", [READ_STEP, AGENT_STEP])
@pytest.mark.parametrize("held", ["deny", "no", "yes"])
def test_a_workflow_step_meets_the_rule(place: Place, step: dict[str, Any], held: str) -> None:
    place.rules(**{"deny" if held == "deny" else "ask": RULES})
    place.model.responses = [_calls(("Read", {"path": ENV})), AIMessage(content="done")]
    with place.open() as client:
        task, run = _run(client, step)
        if held != "deny":
            assert run["status"] == "needs_approval"
            assert run["steps"][-1]["output"].endswith("ask for this (Read(**/*.env)).")
            url = f"/api/scheduled-tasks/{task}/runs/{run['run_id']}/answer"
            client.post(url, json={"approved": held == "yes"})
            run = _settled(client, task, run["run_id"])
    told = [str(m.content) for call in place.model.received for m in call if m.type == "tool"]
    assert (MARK in json.dumps(run) + "".join(told)) is (held == "yes")
    if step is READ_STEP:
        assert run["status"] == ("completed" if held == "yes" else "failed")


@pytest.mark.parametrize("mode", ["manual", "auto", "skip"])
@pytest.mark.parametrize(
    "call",
    [("Read", {"path": ENV}), ("CopyFile", {"source": ENV, "destination": "copy.txt"})],
    ids=lambda c: str(c[0]),
)
def test_an_unattended_turn_waits_for_the_answer(place: Place, call: Call, mode: str) -> None:
    place.rules(ask=RULES)
    place.model.responses = [_calls(call), AIMessage(content="done")]
    with place.open() as client:
        body = {"name": "T", "kind": "manual", "at": "", "prompt": "go", "approval_mode": mode}
        task = client.post("/api/scheduled-tasks", json=body).json()["trigger_id"]
        started = client.post(f"/api/scheduled-tasks/{task}/run", json={}).json()["run"]["run_id"]
        assert _settled(client, task, started)["status"] == "needs_approval"
