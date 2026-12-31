# ruff: noqa: E402
"""Web tests: the activity panel, opening files and the Word review routes."""

import io
from pathlib import Path

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import (
    AIMessage,
)
from PIL import Image

from coscribe.runtime_lg.audit import AuditLog, record_decision
from coscribe.web.routes import threads as threads_routes

from .helpers import (
    FakeToolCallingChatModel,
    _client_lg,
    _run_turn,
    _stub_script_env,
    _tool_call,
    _wait_for_run_status,
)


def test_thread_activity_lists_outputs_references_tools_and_progress_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_script_env(monkeypatch)
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "input.txt").write_text("data", encoding="utf-8")
    script = "open('chart.png', 'w').write('png')"
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call("c1", "TaskCreate", {"content": "Read the input"}),
                    _tool_call("c2", "Read", {"path": "input.txt"}),
                    _tool_call("c3", "Glob", {"path": "."}),
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call("c4", "Write", {"path": "report.md", "content": "# R"}),
                    _tool_call("c5", "Write", {"path": "../outside.md", "content": "x"}),
                ],
            ),
            # Its own turn: a script's files_written is a before/after
            # snapshot of the workspace, so a write running alongside it
            # would be counted as the script's too.
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call("c6", "RunPython", {"script": script, "description": "d"}),
                ],
            ),
            AIMessage(content="done"),
            # The task is left open, so the plan check gives the model one more step.
            AIMessage(content=""),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_activity", "make a report")
        activity = client.get("/api/threads/t_activity/activity").json()

    assert [t["content"] for t in activity["tasks"]] == ["Read the input"]
    # Newest first; the write outside the workspace failed, so it isn't one.
    assert [o["path"] for o in activity["outputs"]] == ["chart.png", "report.md"]
    assert all(o["exists"] and o["openable"] for o in activity["outputs"])
    assert [r["path"] for r in activity["references"]] == ["input.txt"]
    assert {t["name"]: t["count"] for t in activity["tools"]} == {
        "Read": 1,
        "Glob": 1,
        "Write": 1,
        "RunPython": 1,
    }
    assert activity["connectors"] == [] and activity["skills"] == []


def test_conversation_files_keep_the_forks_shared_path_and_local_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "workspace"
    attachment = project / ".coscribe" / "uploads" / "documents" / "brief.txt"
    attachment.parent.mkdir(parents=True)
    attachment.write_text("A brief", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call("c1", "Write", {"path": "report.md", "content": "# First"}),
                ],
            ),
            AIMessage(content="done"),
            AIMessage(
                content="",
                tool_calls=[_tool_call("c2a", "Read", {"path": "report.md"})],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call("c2", "Write", {"path": "report.md", "content": "# Second"}),
                ],
            ),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(
            client,
            "original",
            "Make a report\n\n(Attached files, now in the workspace: "
            ".coscribe/uploads/documents/brief.txt)",
        )
        fork = client.post("/api/threads/original/fork", json={"title": "Plan B"})
        assert fork.status_code == 200
        fork_url = f"/api/threads/{fork.json()['thread_id']}/activity"
        inherited = client.get(fork_url).json()
        assert inherited["attachments"][0]["absolute_path"] == str(attachment.resolve())
        assert inherited["attachments"][0]["inherited"] is True
        assert inherited["outputs"][0]["inherited"] is True
        assert inherited["outputs"][0]["conversation_action"] is None

        _run_turn(client, fork.json()["thread_id"], "Update the report")
        original = client.get("/api/threads/original/activity").json()["outputs"][0]
        updated = client.get(fork_url).json()["outputs"][0]
        assert original["absolute_path"] == updated["absolute_path"] == str(project / "report.md")
        assert original["action"] == "created"
        assert updated["inherited"] is True
        assert updated["conversation_action"] == "edited"
        assert (project / "report.md").read_text(encoding="utf-8") == "# Second"

        (project / "report.md").unlink()
        attachment.unlink()
        after_delete = client.get(fork_url).json()
        assert after_delete["attachments"] == []
        assert not any(file["exists"] for file in after_delete["outputs"])


@pytest.mark.parametrize("build", ["BuildPresentation", "build_pptx_from_pages"])
def test_activity_marks_only_svg_pages_used_by_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, build: str
) -> None:
    from ..test_deck_engine import COVER

    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call("p1", "Write", {"path": "pages/01.svg", "content": COVER}),
                    _tool_call("p2", "Write", {"path": "standalone.svg", "content": COVER}),
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call("p3", build, {"pages_dir": "pages", "path": "deck.pptx"}),
                ],
            ),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "slides_sources", "make a presentation and a separate drawing")
        activity = client.get("/api/threads/slides_sources/activity").json()
        url = "/api/threads/slides_sources/files/download"
        assert client.head(url, params={"path": "deck.pptx"}).status_code == 200
        assert client.head(url, params={"path": "deck-final.pptx"}).status_code == 404

    assert {f["path"]: f.get("presentation_source", False) for f in activity["outputs"]} == {
        "deck.pptx": False,
        "pages/01.svg": True,
        "standalone.svg": False,
    }


def test_thread_activity_marks_files_created_edited_and_read_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "notes.txt").write_text("keep", encoding="utf-8")
    (workspace / "plan.md").write_text("old line", encoding="utf-8")
    (workspace / "draft.md").write_text("old", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call("c1", "Read", {"path": "notes.txt"}),
                    _tool_call("c2", "Read", {"path": "plan.md"}),
                    _tool_call("c2b", "Read", {"path": "draft.md"}),
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call(
                        "c3", "Edit", {"path": "plan.md", "old_text": "old", "new_text": "new"}
                    ),
                    _tool_call("c4", "Write", {"path": "draft.md", "content": "replaced"}),
                    _tool_call("c5", "Write", {"path": "summary.md", "content": "# S"}),
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[_tool_call("c6", "Write", {"path": "summary.md", "content": "# S2"})],
            ),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_activity_actions", "tidy up")
        activity = client.get("/api/threads/t_activity_actions/activity").json()

    # summary.md was made here, so it stays "created" after being rewritten;
    # draft.md existed (its old line was removed) and plan.md was read first.
    assert {o["path"]: o["action"] for o in activity["outputs"]} == {
        "summary.md": "created",
        "draft.md": "edited",
        "plan.md": "edited",
    }
    assert [(r["path"], r["action"]) for r in activity["references"]] == [("notes.txt", "read")]


def test_a_file_sent_untouched_is_among_the_references_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "signed.pdf").write_bytes(b"%PDF-1.4")
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[_tool_call("c1", "Write", {"path": "new.md", "content": "# N"})],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call(
                        "c2", "SendUserFile", {"paths": ["signed.pdf", "new.md", "gone.pdf"]}
                    )
                ],
            ),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_activity_sent", "send it")
        activity = client.get("/api/threads/t_activity_sent/activity").json()

    assert [(o["path"], o["action"]) for o in activity["outputs"]] == [("new.md", "created")]
    assert [(r["path"], r["action"]) for r in activity["references"]] == [("signed.pdf", "read")]


def test_thread_activity_leaves_scratch_folders_out_of_the_outputs_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run that checks its work leaves renders and test files behind;
    those aren't what the person asked for."""
    (tmp_path / "workspace").mkdir()
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call("c1", "Write", {"path": "report.md", "content": "# R"}),
                    _tool_call("c2", "Write", {"path": "qa/page-1.md", "content": "x"}),
                    _tool_call("c3", "Write", {"path": ".cache/x.md", "content": "x"}),
                    _tool_call("c4", "Write", {"path": "out/qa.md", "content": "x"}),
                ],
            ),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_activity_scratch", "write")
        activity = client.get("/api/threads/t_activity_scratch/activity").json()

    assert sorted(o["path"] for o in activity["outputs"]) == ["out/qa.md", "report.md"]


def test_thread_activity_leaves_out_files_the_assistant_made_and_removed_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call("c1", "Write", {"path": "report.md", "content": "# R"}),
                    _tool_call("c2", "Write", {"path": "check.png", "content": "x"}),
                ],
            ),
            AIMessage(
                content="", tool_calls=[_tool_call("c3", "DeleteFile", {"path": "check.png"})]
            ),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        _run_turn(client, "t_activity_removed", "write")
        activity = client.get("/api/threads/t_activity_removed/activity").json()

    assert [o["path"] for o in activity["outputs"]] == ["report.md"]


def test_opening_a_thread_file_only_hands_documents_to_the_os_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        threads_routes,
        "open_in_os",
        lambda path, *, reveal: opened.append((path.name, reveal)),
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "report.xlsx").write_bytes(b"x")
    (workspace / "run.bat").write_text("echo hi", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("s", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        url = "/api/threads/t_files/files/open"
        doc = client.post(url, json={"path": "report.xlsx"})
        script = client.post(url, json={"path": "run.bat"})
        revealed = client.post(url, json={"path": "run.bat", "reveal": True})
        outside = client.post(url, json={"path": "../secret.txt"})
        raw = "/api/threads/t_files/files/download"
        download = client.get(raw, params={"path": "report.xlsx"})
        missing = client.get(raw, params={"path": "nope.xlsx"})
        head = client.head(raw, params={"path": "report.xlsx"})
        preview = client.get(raw, params={"path": "report.xlsx", "v": "revision"})
        denied = client.get(raw, params={"path": "../secret.txt", "download": "1"})

    assert doc.status_code == 200 and script.status_code == 400
    assert revealed.status_code == 200 and outside.status_code == 404
    assert opened == [("report.xlsx", False), ("run.bat", True)]
    assert download.status_code == 200 and download.content == b"x"
    assert "report.xlsx" in download.headers["content-disposition"]
    assert missing.status_code == denied.status_code == 404
    assert head.status_code == 200
    for response in (download, missing, denied, head):
        assert response.headers.get("cache-control") == "no-store"
    assert preview.content == b"x" and "cache-control" not in preview.headers


def test_the_slides_routes_read_a_built_deck_and_draw_its_slides_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.office.pptx.engine import build_deck

    from ..test_deck_engine import COVER

    pages = tmp_path / "workspace" / "q3"
    pages.mkdir(parents=True)
    (pages / "01.svg").write_text(COVER, encoding="utf-8")
    assert build_deck(pages, pages.parent / "q3.pptx").ok
    (pages.parent / "notes.txt").write_text("x", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        url = "/api/threads/t_slides/slides"
        deck = client.get(url, params={"path": "q3.pptx"})
        svg = client.get(f"{url}/0/svg", params={"path": "q3.pptx"})
        past_end = client.get(f"{url}/1/svg", params={"path": "q3.pptx"})
        page = client.get(f"{url}/export", params={"path": "q3.pptx", "format": "html"})
        basic = client.get(f"{url}/export", params={"path": "q3.pptx", "format": "pptx-basic"})
        unknown = client.get(f"{url}/export", params={"path": "q3.pptx", "format": "key"})
        not_a_deck = client.get(url, params={"path": "notes.txt"})
        outside = client.get(url, params={"path": "../q3.pptx"})
        (pages / "01.svg").write_text("<svg", encoding="utf-8")
        broken = client.get(f"{url}/0/svg", params={"path": "q3.pptx"})

    assert deck.status_code == 200 and [s["name"] for s in deck.json()["slides"]] == ["01.svg"]
    assert svg.headers["content-type"] == "image/svg+xml"
    assert "default-src 'none'" in svg.headers["content-security-policy"]
    assert svg.text.startswith("<svg")
    assert past_end.status_code == 404
    assert page.status_code == 200 and page.text.count("data:image/svg+xml") == 1
    assert "attachment; filename*=UTF-8''q3.html" == page.headers["content-disposition"]
    assert basic.status_code == 200 and basic.content[:2] == b"PK"
    assert unknown.status_code == 400
    assert not_a_deck.status_code == 404 and outside.status_code == 404
    # The parser's own message (with the page's path) stays on the server.
    assert broken.status_code == 400 and "01.svg" not in broken.text


def test_the_slides_routes_show_a_deck_coscribe_did_not_build_read_only_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pypdfium2 as pdfium
    from pptx import Presentation

    from coscribe.tools.office.pptx.engine import view_foreign

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_textbox(0, 0, 800000, 400000).text = "Before"
    prs.save(str(workspace / "theirs.pptx"))

    def office(source: Path, target: Path, to_format: str, timeout: float) -> str | None:
        if not drawn:
            return None
        pdf = pdfium.PdfDocument.new()
        pdf.new_page(960, 540)
        pdf.save(str(target))
        return "PowerPoint.Application"

    monkeypatch.setattr(view_foreign, "convert", office)
    fake_model = FakeToolCallingChatModel(responses=[])
    drawn = False
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        url = "/api/threads/t_foreign/slides"
        without_program = client.get(url, params={"path": "theirs.pptx"})
        drawn = True
        deck = client.get(url, params={"path": "theirs.pptx"})
        svg = client.get(f"{url}/0/svg", params={"path": "theirs.pptx"})
        edit = client.get(f"{url}/0/parts", params={"path": "theirs.pptx"})

        native = deck.json()["native"]
        change = {
            "path": "theirs.pptx",
            "slide_id": native["slides"][0]["id"],
            "target": native["slides"][0]["objects"][0]["id"],
            "action": "text",
            "value": "After",
            "version": native["version"],
        }
        assert client.post(f"{url}/native", data=change).status_code == 200
        assert client.post(f"{url}/native", data=change).status_code == 409
        saved = Presentation(str(workspace / "theirs.pptx"))
        assert saved.slides[0].shapes[0].text == "After"

    # Without an office program the panel keeps saying it was not built by coscribe.
    assert without_program.status_code == 409 and without_program.json()["built"] is False
    assert deck.status_code == 200 and deck.json()["readOnly"] is True
    assert svg.status_code == 200 and "data:image/png;base64," in svg.text
    assert edit.status_code == 409


def test_the_slides_edit_routes_read_parts_and_save_a_section_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.office.pptx.engine import build_deck

    from ..test_deck_engine import COVER

    pages = tmp_path / "workspace" / "q3"
    pages.mkdir(parents=True)
    (pages / "01.svg").write_text(COVER, encoding="utf-8")
    assert build_deck(pages, pages.parent / "q3.pptx").ok
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        url = "/api/threads/t_edit/slides/0"
        parts = client.get(f"{url}/parts", params={"path": "q3.pptx"}).json()
        body = {"path": "q3.pptx", "source": parts["source"], "version": parts["version"]}
        missing = (
            '<img id="new-00000000000040008000000000000001" src="missing.png" '
            'style="left:1px;top:1px;width:80px;height:60px"/>'
        )
        broken = parts["source"].replace("</section>", missing + "</section>")
        unsafe = client.put(f"{url}/source", json={**body, "source": broken})
        assert unsafe.status_code == 400
        assert "Change not saved" in unsafe.json()["error"] and "missing.png" not in unsafe.text
        saved = client.put(f"{url}/source", json=body)
        stale = client.put(f"{url}/source", json=body)
        fresh = {**body, "version": saved.json()["version"]}
        refused = client.put(f"{url}/source", json={**fresh, "source": "<section><b/></section>"})
        past_end = client.put("/api/threads/t_edit/slides/3/source", json=fresh)
        png = io.BytesIO()
        Image.new("RGB", (8, 4)).save(png, "PNG")
        assets = "/api/threads/t_edit/slides/assets"
        upload = {"path": "q3.pptx", "index": "0", "version": fresh["version"]}
        late = client.post(
            assets,
            data={**upload, "version": body["version"]},
            files={"file": ("late.png", png.getvalue())},
        )
        assert late.status_code == 409 and not (pages / "assets/late.png").exists()
        picture = client.post(assets, data=upload, files={"file": ("a.png", png.getvalue())})
        not_one = client.post(assets, data=upload, files={"file": ("a.png", b"hi")})
        arrange = "/api/threads/t_edit/slides/arrange"

        def selection() -> dict[str, str]:
            path = {"path": "q3.pptx"}
            read = client.get("/api/threads/t_edit/slides", params=path)
            return {**path, "version": read.json()["version"]}

        copied = client.post(arrange, json={**selection(), "action": "duplicate", "index": 0})
        last = client.post(arrange, json={**selection(), "action": "delete", "index": 1})
        only = client.post(arrange, json={**selection(), "action": "delete", "index": 0})

    assert parts["kind"] == "page" and parts["parts"]
    assert saved.status_code == 200 and saved.json()["name"] == "01.html"
    # Renumbered by the copy and the delete below.
    assert (pages / "01-slide.html").is_file() and not (pages / "01.svg").exists()
    assert stale.status_code == 409 and stale.json()["changed"] == "slide"
    assert refused.status_code == 400 and "<b" not in refused.text
    assert past_end.status_code == 404
    import hashlib

    assert picture.json() == {
        "src": "assets/a.png",
        "width": 8,
        "height": 4,
        "sha256": hashlib.sha256(png.getvalue()).hexdigest(),
        "format": "PNG",
    }
    assert not_one.status_code == 400
    assert copied.json()["index"] == 1 and last.json()["index"] == 0
    assert copied.json()["receipt"]["requested"] == ["duplicate slide 1"]
    assert last.json()["receipt"]["requested"] == ["delete slide 2"]
    assert only.status_code == 400


def test_the_slides_comment_routes_add_reply_resolve_and_delete_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.office.pptx.engine import build_deck

    from ..test_deck_engine import COVER

    monkeypatch.chdir(tmp_path)
    pages = tmp_path / "workspace" / "q3"
    pages.mkdir(parents=True)
    (pages / "01.svg").write_text(COVER, encoding="utf-8")
    assert build_deck(pages, pages.parent / "q3.pptx").ok
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        url = "/api/threads/t_comments/slides/comments"
        new = {"path": "q3.pptx", "slide": "01", "x": 0.2, "y": 0.3, "element": "Title"}
        made = client.post(url, json={**new, "text": "Shorter title?", "sent": True}).json()
        empty = client.post(url, json={**new, "text": ""})
        reply = client.post(
            f"{url}/{made['id']}/replies",
            json={"path": "q3.pptx", "text": "Done.", "from_coscribe": True},
        )
        resolved = client.post(f"{url}/{made['id']}", json={"path": "q3.pptx", "resolved": True})
        listed = client.get(url, params={"path": "q3.pptx"}).json()
        deleted = client.delete(f"{url}/{made['id']}", params={"path": "q3.pptx"})
        gone = client.post(f"{url}/{made['id']}", json={"path": "q3.pptx", "resolved": False})
        after = client.get(url, params={"path": "q3.pptx"}).json()

    assert made["author"] == "" and made["sent"] is True
    assert empty.status_code == 422
    assert (reply.json()["author"], reply.json()["by"]) == ("Coscribe", "coscribe")
    assert resolved.json() == {"resolved": True}
    assert listed[0]["resolved"] and listed[0]["replies"][0]["text"] == "Done."
    assert deleted.status_code == 200 and gone.status_code == 404 and after == []


def test_a_saved_run_waits_for_a_folder_it_hasnt_been_allowed_then_carries_on_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    workflow = {
        "inputs": [{"name": "dest"}],
        "steps": [
            {"id": "save", "kind": "tool", "title": "Save the report", "tool": "Write",
             "args": {"path": "{{dest}}", "content": "report"}},
        ],
    }  # fmt: skip
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        created = client.post(
            "/api/scheduled-tasks",
            json={"name": "Report", "kind": "manual", "at": "", "workflow": workflow},
        )
        task = created.json()
        target = str(elsewhere / "out.txt")
        started = client.post(
            f"/api/scheduled-tasks/{task['trigger_id']}/run", json={"inputs": {"dest": target}}
        )
        run = started.json()["run"]
        parked = _wait_for_run_status(client, task["trigger_id"], run["run_id"])
        declined_early = (elsewhere / "out.txt").exists()

        answered = client.post(
            f"/api/scheduled-tasks/{task['trigger_id']}/runs/{run['run_id']}/answer",
            json={"approved": True},
        )
        finished = _wait_for_run_status(client, task["trigger_id"], run["run_id"])
        saved = client.get("/api/scheduled-tasks").json()
        permissions = client.post(
            "/api/workflows/permissions",
            json={"workflow": workflow, "trigger_id": task["trigger_id"]},
        ).json()

    waiting = parked["steps"][-1]
    assert parked["status"] == "needs_approval"
    assert waiting["status"] == "waiting"
    assert waiting["permission"]["kind"] == "folder"
    assert waiting["permission"]["target"] == str(elsewhere)
    assert not declined_early
    assert answered.status_code == 200
    assert finished["status"] == "completed", finished
    assert (elsewhere / "out.txt").read_text(encoding="utf-8") == "report"
    granted = next(t for t in saved if t["trigger_id"] == task["trigger_id"])
    assert granted["permissions"] == {"folders": [str(elsewhere)]}
    assert permissions["permissions"]["folders"] == [str(elsewhere)]


def test_folder_brief_shows_in_activity_and_can_be_read_again_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "budget.xlsx").write_text("x", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="Budget workbooks.")])
    workspace = str(tmp_path / "workspace")
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        before = client.get("/api/threads/t_brief/activity").json()["folders"]
        written = client.post("/api/threads/t_brief/folder-brief", json={"path": workspace})
        after = client.get("/api/threads/t_brief/activity").json()["folders"]
        elsewhere = client.post("/api/threads/t_brief/folder-brief", json={"path": str(tmp_path)})

    assert [(f["path"], f["brief"], f["writing"]) for f in before] == [(workspace, "", False)]
    assert written.json()["brief"] == "Budget workbooks."
    assert after[0]["brief"] == "Budget workbooks." and after[0]["written_at"]
    assert elsewhere.status_code == 404


def test_a_folders_own_notes_wait_in_activity_until_the_person_uses_them_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notes = tmp_path / "workspace" / ".coscribe" / "memory.md"
    notes.parent.mkdir(parents=True)
    notes.write_text("- Sent versions live in final/.\n", encoding="utf-8")
    workspace = str(tmp_path / "workspace")
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="A folder.")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        before = client.get("/api/threads/t_notes/activity").json()["folders"]
        shown = before[0]["workspace"].pop("revision")
        notes.write_text("- Sent versions live in sent/.\n", encoding="utf-8")
        answer = {"path": workspace, "revision": shown}
        stale = client.post("/api/threads/t_notes/workspace-notes", json=answer)
        answer["revision"] = stale.json()["workspace"]["revision"]
        used = client.post("/api/threads/t_notes/workspace-notes", json=answer)
        after = client.get("/api/threads/t_notes/activity").json()["folders"]
        elsewhere = client.post(
            "/api/threads/t_notes/workspace-notes", json={**answer, "path": str(tmp_path)}
        )
        unnamed = client.post("/api/threads/t_notes/workspace-notes", json={"path": workspace})

    assert before[0]["workspace"] == {
        "notes": True,
        "skills": [],
        "skills_left_out": [],
        "settings": False,
        "rules": {"deny": [], "ask": [], "allow": []},
        "rules_changed": False,
        "rules_ending": {"deny": [], "ask": []},
        "variables": {},
        "connectors": [],
        "trusted": False,
    }
    assert stale.status_code == 409 and stale.json()["workspace"]["trusted"] is False
    assert used.json()["workspace"]["trusted"] is True
    assert after[0]["workspace"]["trusted"] is True
    assert elsewhere.status_code == 404
    assert unnamed.status_code == 422


def test_thread_activity_counts_the_approvals_of_that_conversation_only_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = AuditLog(tmp_path / "state")
    for thread_id, reason, asked_because in [
        ("t_asks", "human", "command_unsandboxed"),
        ("t_asks", "human", "command_unsandboxed"),
        ("t_asks", "auto_review", None),
        ("t_other", "human", "approval_mode"),
    ]:
        record_decision(
            log,
            thread_id=thread_id,
            tool_name="RunCommandInBackground",
            arguments={},
            decision="approve",
            reason=reason,  # type: ignore[arg-type]
            asked_because=asked_because,  # type: ignore[arg-type]
        )
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="done")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        activity = client.get("/api/threads/t_asks/activity").json()

    assert activity["approvals"] == {
        "asked": 2,
        "trail": [
            {
                "tool": "RunCommandInBackground",
                "reason": "command_unsandboxed",
                "outcome": "approve",
            }
        ]
        * 2,
        "asked_because": [{"reason": "command_unsandboxed", "count": 2}],
        "approved_without_asking": 1,
    }
