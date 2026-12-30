# ruff: noqa: E402
"""Web tests: the Doc editor's routes (decision 0025)."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from .helpers import FakeToolCallingChatModel, _client_lg

CONTENT = "---\ncoscribe: doc\ntitle: Plan\n---\n\n# Plan\n\nFirst paragraph.\n\n- one\n- two\n"
URL = "/api/threads/t_one/doc/blocks"


def _workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "plan.md").write_text(CONTENT, encoding="utf-8")
    return workspace


def test_the_blocks_are_read_and_the_changed_one_is_saved_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        read = client.get(URL, params={"path": "plan.md"}).json()
        edits = [{"op": "replace", "index": 1, "expected": "First paragraph.", "text": "Changed."}]
        body = {"path": "plan.md", "version": read["version"], "edits": edits}
        saved = client.put(URL, json=body)
        stale = client.put(URL, json=body)

    assert [b["kind"] for b in read["blocks"]] == ["heading", "paragraph", "list"]
    assert saved.status_code == 200
    assert saved.json()["blocks"][1]["text"] == "Changed."
    assert saved.json()["version"] != read["version"]
    assert (workspace / "plan.md").read_text(encoding="utf-8") == CONTENT.replace(
        "First paragraph.", "Changed."
    )
    assert stale.status_code == 409 and stale.json()["changed"] is True


def test_two_sessions_cannot_both_save_the_same_doc_revision_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = _workspace(tmp_path) / "plan.md"
    path = {"path": file.name}
    model = FakeToolCallingChatModel(responses=[])
    urls = [URL, URL.replace("t_one", "t_two")]
    drafts = {}
    with _client_lg(tmp_path, monkeypatch, model) as client:
        first, second = [client.get(url, params=path).json() for url in urls]
        assert first == second
        for url, text in zip(urls, ("From A.", "From B."), strict=True):
            draft = {
                "id": "217b0b33-37aa-46d8-9d8b-78418a4d11c6",
                "sequence": 1,
                "version": first["version"],
                "edits": [
                    {"op": "replace", "index": 1, "expected": "First paragraph.", "text": text}
                ],
            }
            drafts[url] = draft
            kept = client.put(url.replace("blocks", "drafts"), json={**path, **draft})
            assert kept.json() == {"accepted": True}

        with ThreadPoolExecutor(max_workers=2) as pool:
            writes = {
                url: pool.submit(
                    client.put,
                    url,
                    json={**path, "version": first["version"], "edits": draft["edits"]},
                )
                for url, draft in drafts.items()
            }
            responses = {
                write.result().status_code: (url, write.result()) for url, write in writes.items()
            }
        assert responses.keys() == {200, 409}
        winner, saved = responses[200]
        loser, conflict = responses[409]
        assert conflict.json()["changed"] is True
        assert saved.json()["blocks"][1]["text"] == drafts[winner]["edits"][0]["text"]
        published = file.read_bytes()
        for url in urls:
            assert client.get(url, params=path).json() == saved.json()

    with _client_lg(tmp_path, monkeypatch, model) as client:
        fresh = client.get(loser, params=path).json()
        assert fresh == saved.json()
        (recovered,) = client.get(loser.replace("blocks", "drafts"), params=path).json()
        assert recovered == drafts[loser]
        assert file.read_bytes() == published

        # Only an explicit reapply against the freshly read paragraph may replace it.
        edit = {**recovered["edits"][0], "expected": fresh["blocks"][1]["text"]}
        applied = client.put(loser, json={**path, "version": fresh["version"], "edits": [edit]})
        assert applied.status_code == 200
        assert file.read_text(encoding="utf-8") == CONTENT.replace("First paragraph.", edit["text"])


def test_what_is_not_a_doc_or_cannot_be_saved_is_refused_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "notes.md").write_text("# Just notes\n", encoding="utf-8")
    (workspace / "notes.txt").write_text("x", encoding="utf-8")
    (workspace / "broken.md").write_bytes(b"\xff\xfe\x00 not text")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        missing = client.get(URL, params={"path": "nope.md"})
        no_marker = client.get(URL, params={"path": "notes.md"})
        not_markdown = client.get(URL, params={"path": "notes.txt"})
        outside = client.get(URL, params={"path": "../secret.md"})
        broken = client.get(URL, params={"path": "broken.md"})
        read = client.get(URL, params={"path": "plan.md"}).json()
        bad = client.put(
            URL,
            json={
                "path": "plan.md",
                "version": read["version"],
                "edits": [{"op": "delete", "index": 1, "expected": "something else"}],
            },
        )
        unmarked = client.put(URL, json={"path": "notes.md", "version": "x", "edits": []})

    assert [r.status_code for r in (missing, no_marker, not_markdown, outside)] == [404] * 4
    assert unmarked.status_code == 404
    assert broken.status_code == 422 and "utf" not in broken.json()["error"].lower()
    assert bad.status_code == 400 and "Block 1 changed" in bad.json()["error"]
    assert (workspace / "plan.md").read_text(encoding="utf-8") == CONTENT


def test_a_change_made_behind_the_editor_can_be_undone_and_done_again_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        first = client.get(URL, params={"path": "plan.md"}).json()
        (workspace / "plan.md").write_text(CONTENT + "\nAdded by coscribe.\n", encoding="utf-8")
        second = client.get(URL, params={"path": "plan.md"}).json()
        restore = "/api/threads/t_one/doc/restore"
        undone = client.post(
            restore,
            json={"path": "plan.md", "version": second["version"], "to": first["version"]},
        )
        redone = client.post(
            restore,
            json={"path": "plan.md", "version": first["version"], "to": second["version"]},
        )
        stale = client.post(
            restore,
            json={"path": "plan.md", "version": first["version"], "to": second["version"]},
        )
        gone = client.post(
            restore,
            json={"path": "plan.md", "version": second["version"], "to": "deadbeef"},
        )

    assert undone.status_code == 200 and undone.json()["version"] == first["version"]
    assert redone.status_code == 200 and redone.json()["version"] == second["version"]
    assert "Added by coscribe." in (workspace / "plan.md").read_text(encoding="utf-8")
    assert stale.status_code == 409
    assert gone.status_code == 404


def test_a_comment_is_added_answered_resolved_and_deleted_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # The name is kept in .env.
    _workspace(tmp_path)
    base = "/api/threads/t_one/doc/comments"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        client.post("/api/config", json={"updates": {"COSCRIBE_USER_NAME": "Coscribe"}})
        made = client.post(
            base, json={"path": "plan.md", "block": 1, "text": "Is this right?", "sent": True}
        ).json()
        answered = client.post(
            f"{base}/{made['id']}/replies",
            json={"path": "plan.md", "text": "Yes, checked.", "from_coscribe": True},
        )
        mine = client.post(
            f"{base}/{made['id']}/replies", json={"path": "plan.md", "text": "Thanks."}
        )
        resolved = client.post(f"{base}/{made['id']}", json={"path": "plan.md", "resolved": True})
        listed = client.get(base, params={"path": "plan.md"}).json()
        deleted = client.delete(f"{base}/{made['id']}", params={"path": "plan.md"})
        after = client.get(base, params={"path": "plan.md"}).json()

    assert made["anchor"]["text"] == "First paragraph." and made["sent"] is True
    assert made["author"] == "Coscribe"  # The name this person set.
    assert answered.status_code == mine.status_code == 200
    assert [(r["author"], r["by"]) for r in listed[0]["replies"]] == [
        ("Coscribe", "coscribe"),
        ("Coscribe", "person"),
    ]
    assert resolved.json() == {"resolved": True, "sent": None}
    assert listed[0]["resolved"] is True and listed[0]["block"] == 1
    assert [r["text"] for r in listed[0]["replies"]] == ["Yes, checked.", "Thanks."]
    assert deleted.json() == {"deleted": made["id"]} and after == []


def test_a_comment_on_a_paragraph_that_moved_goes_with_it_or_says_so_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _workspace(tmp_path)
    base = "/api/threads/t_one/doc/comments"
    new = {"path": "plan.md", "block": 0, "text": "Is this right?"}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        moved = client.post(base, json={**new, "block_text": "First paragraph."})
        gone = client.post(base, json={**new, "block_text": "A paragraph deleted since."})
        listed = client.get(base, params={"path": "plan.md"}).json()

    assert moved.json()["anchor"]["text"] == "First paragraph."
    assert gone.status_code >= 400 and "changed" in gone.json()["error"]
    assert len(listed) == 1


def test_a_picture_is_added_and_read_back_and_only_pictures_of_the_doc_are_served_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import io

    from PIL import Image

    workspace = _workspace(tmp_path)
    (workspace / "secret.png").write_bytes(b"secret")
    picture = io.BytesIO()
    Image.new("RGB", (2, 2), "blue").save(picture, "PNG")
    base = "/api/threads/t_one/doc/asset"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        added = client.post(
            base, data={"path": "plan.md"}, files={"file": ("dot.png", picture.getvalue())}
        )
        src = added.json()["src"]
        got = client.get(base, params={"path": "plan.md", "src": src})
        outside = client.get(base, params={"path": "plan.md", "src": "../secret.png"})
        bad = client.post(
            base, data={"path": "plan.md"}, files={"file": ("dot.png", b"not a picture")}
        )
        no_doc = client.post(
            base, data={"path": "nope.md"}, files={"file": ("dot.png", picture.getvalue())}
        )

    assert added.status_code == 200 and src == "plan.doc/assets/dot.png"
    assert got.status_code == 200 and got.headers["content-type"] == "image/png"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert outside.status_code == 404
    assert bad.status_code == 400 and bad.json()["error"] == "That file is not a picture"
    assert no_doc.status_code == 404


def test_a_comment_keeps_its_quote_and_can_be_edited_and_sent_later_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _workspace(tmp_path)
    base = "/api/threads/t_one/doc/comments"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        made = client.post(
            base, json={"path": "plan.md", "block": 1, "text": "Why?", "quote": "First"}
        ).json()
        edited = client.put(f"{base}/{made['id']}", json={"path": "plan.md", "text": "Why so?"})
        sent = client.post(f"{base}/{made['id']}", json={"path": "plan.md", "sent": True})
        blank = client.put(f"{base}/{made['id']}", json={"path": "plan.md", "text": " "})
        missing = client.put(f"{base}/nope", json={"path": "plan.md", "text": "x"})
        listed = client.get(base, params={"path": "plan.md"}).json()

    assert edited.json() == {"text": "Why so?"} and sent.status_code == 200
    assert blank.status_code == 400 and missing.status_code == 404
    assert (listed[0]["quote"], listed[0]["text"]) == ("First", "Why so?")
    assert (listed[0]["sent"], listed[0]["resolved"]) == (True, False)


def test_a_doc_is_exported_as_a_word_file_and_nothing_is_kept_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "notes.md").write_text("# Just notes\n", encoding="utf-8")
    url = "/api/threads/t_one/doc/export"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        stale = client.post(url, json={"path": "plan.md", "version": "earlier"})
        assert stale.status_code == 409 and "Word export stopped" in stale.json()["error"]
        made = client.post(url, json={"path": "plan.md"})
        plain = client.post(url, json={"path": "notes.md"})
        outside = client.post(url, json={"path": "../x.md"})

    assert made.status_code == 200 and made.content[:2] == b"PK"
    assert "wordprocessingml" in made.headers["content-type"]
    assert (plain.status_code, outside.status_code) == (404, 404)
    assert sorted(p.name for p in workspace.iterdir()) == ["notes.md", "plan.md"]


def test_word_converts_the_bytes_that_passed_the_version_check_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from io import BytesIO

    from docx import Document

    file = _workspace(tmp_path) / "plan.md"
    url = "/api/threads/t_one/doc/export"
    original_read = Path.read_bytes

    def replace_after_read(path: Path) -> bytes:
        data = original_read(path)
        if path == file:
            path.write_text(CONTENT.replace("First paragraph.", "Later edit."), encoding="utf-8")
        return data

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        version = client.get(URL, params={"path": file.name}).json()["version"]
        body = {"path": file.name, "version": version}
        # A second read for conversion would silently pick up the replacement.
        with monkeypatch.context() as patch:
            patch.setattr(Path, "read_bytes", replace_after_read)
            made = client.post(url, json=body)
        assert client.post(url, json=body).status_code == 409

    assert made.status_code == 200
    lines = [p.text for p in Document(BytesIO(made.content)).paragraphs]
    assert "First paragraph." in lines and "Later edit." not in lines


def test_what_cannot_be_commented_on_is_refused_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    (workspace / "notes.md").write_text("# Just notes\n", encoding="utf-8")
    (workspace / "broken.md").write_bytes(b"\xff\xfe\x00 not text")
    base = "/api/threads/t_one/doc/comments"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        no_file = client.get(base, params={"path": "nope.md"})
        no_marker = client.post(base, json={"path": "notes.md", "block": 0, "text": "x"})
        outside = client.get(base, params={"path": "../secret.md"})
        bad_block = client.post(base, json={"path": "plan.md", "block": 40, "text": "x"})
        broken = client.get(base, params={"path": "broken.md"})
        broken_add = client.post(base, json={"path": "broken.md", "block": 0, "text": "x"})
        empty = client.post(base, json={"path": "plan.md", "block": 0, "text": ""})
        unknown = client.post(f"{base}/nope", json={"path": "plan.md", "resolved": True})
        unknown_reply = client.post(f"{base}/nope/replies", json={"path": "plan.md", "text": "x"})
        unknown_delete = client.delete(f"{base}/nope", params={"path": "plan.md"})

    assert [r.status_code for r in (no_file, no_marker, outside)] == [404, 404, 404]
    assert bad_block.status_code == 400 and bad_block.json()["error"] == "There is no such block"
    # What a parser says about a file that is not text is not shown.
    assert [r.status_code for r in (broken, broken_add)] == [422, 422]
    assert all("utf" not in r.text.lower() for r in (broken, broken_add))
    assert empty.status_code == 422
    assert [r.status_code for r in (unknown, unknown_reply, unknown_delete)] == [404] * 3


def test_private_drafts_survive_a_server_restart_and_late_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    url = "/api/threads/t_one/doc/drafts"
    path = {"path": "plan.md"}
    edit = {"op": "replace", "index": 0, "expected": "# Plan", "text": "# Private notes"}
    draft = {
        "id": "217b0b33-37aa-46d8-9d8b-78418a4d11c6",
        "sequence": 2,
        "version": "original",
        "edits": [edit],
    }
    model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert client.get(url, params=path).json() == []
        assert client.put(url, json={**path, **draft}).status_code == 200
        assert client.put(url, json={**path, **draft, "sequence": 1, "edits": []}).json() == {
            "accepted": False
        }
        assert (workspace / "plan.md").read_text(encoding="utf-8") == CONTENT
        assert list(workspace.iterdir()) == [workspace / "plan.md"]

    (workspace / "plan.md").write_text(CONTENT.replace("Plan", "New"), encoding="utf-8")
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert client.get(url, params=path).json() == [draft]
        assert client.get(url.replace("t_one", "t_two"), params=path).json() == []
        assert client.put(url, json={**path, **draft, "edits": []}).json() == {"accepted": True}
        assert client.put(url, json={**path, **draft}).json() == {"accepted": False}
        assert client.get(url, params=path).json() == []
        assert "# New" in (workspace / "plan.md").read_text(encoding="utf-8")


def test_doc_drafts_require_current_access_to_the_original_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = _workspace(tmp_path) / "plan.md"
    other = tmp_path / "other"
    other.mkdir()
    (other / "plan.md").write_text(CONTENT, encoding="utf-8")
    draft = {
        "path": str(original),
        "id": "87394253-84c7-49d5-9544-9a39750a34e7",
        "sequence": 1,
        "version": "old",
        "edits": [{"op": "insert", "after": 0, "afterText": "# Plan", "text": "Mine"}],
    }
    url = "/api/threads/t_one/doc/drafts"
    model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert client.put(url, json=draft).status_code == 200
        kept = client.get(url, params={"path": "plan.md"}).json()
        assert kept[0]["edits"] == draft["edits"]
    with _client_lg(tmp_path, monkeypatch, model, workspace_root=other) as client:
        assert client.get(url, params={"path": str(original)}).status_code == 404
        assert client.put(url, json=draft).status_code == 404
        assert client.get(url, params={"path": "plan.md"}).json() == []


@pytest.mark.parametrize("destination", ["{src}", '{src} "Quarterly sales"', "<{src}>"])
def test_doc_word_export_keeps_picture_size_and_missing_picture_note_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, destination: str
) -> None:
    import io

    from docx import Document
    from docx.shared import Inches
    from PIL import Image

    workspace = _workspace(tmp_path)
    picture = io.BytesIO()
    Image.new("RGB", (192, 96), "blue").save(picture, "PNG", dpi=(300, 300))
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        upload = client.post(
            "/api/threads/t_one/doc/asset",
            data={"path": "plan.md"},
            files={"file": ("chart.png", picture.getvalue())},
        )
        src = destination.format(src=upload.json()["src"])
        body = CONTENT + f"\nBefore ![chart]({src}) after\n\n![gone](plan.doc/assets/gone.png)\n"
        (workspace / "plan.md").write_text(body, encoding="utf-8")
        result = client.post("/api/threads/t_one/doc/export", json={"path": "plan.md"})

    assert result.status_code == 200
    doc = Document(io.BytesIO(result.content))
    (image,) = doc.inline_shapes
    assert (image.width, image.height) == (Inches(2), Inches(1))
    assert doc.paragraphs[-2].text == "Before  after"
    assert doc.paragraphs[-1].text == "[Picture: gone]"
    assert next(iter(doc.part.package.image_parts)).blob == picture.getvalue()
