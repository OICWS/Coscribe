"""Exercise registered writers with synthetic ordinary documents."""

from pathlib import Path

import pytest

from coscribe import file_history

from .test_file_history import known_request, rows
from .test_office_revision_checks import _cells, _conversation


def _book(path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Font

    book = Workbook()
    sheet = book.active
    sheet["A1"] = 1
    sheet["A1"].font = Font(bold=True)
    sheet["A2"] = "=A1+1"
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=1, min_row=1, max_row=2))
    sheet.add_chart(chart, "C1")
    book.save(path)


def _word(path: Path) -> None:
    from io import BytesIO

    from docx import Document
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    from PIL import Image

    picture = BytesIO()
    Image.new("RGB", (12, 12), "red").save(picture, "PNG")
    doc = Document()
    doc.add_picture(picture)
    doc.add_paragraph("old")
    doc.add_paragraph()._p.append(
        parse_xml(
            f'<w:ins {nsdecls("w")} w:id="1" w:author="Example"><w:r><w:t>Added</w:t></w:r></w:ins>'
        )
    )
    doc.save(path)


@pytest.mark.parametrize(
    "name", ["Write", "CopyFile", "ReplaceDocumentText", "WriteCells", "WritePdf", "EditPdf"]
)
def test_registered_save_keeps_exact_bytes(tmp_path: Path, name: str) -> None:
    import hashlib
    import sqlite3

    root = tmp_path / "workspace"
    tools = _conversation(root, "chat")
    state = tmp_path / "state"
    state.mkdir(exist_ok=True)
    path = root / "note.txt"
    args: dict = {"content": "new"}
    if name == "WriteCells":
        path = root / "book.xlsx"
        _book(path)
        args = {"blocks": _cells(5), "overwrite": True}
    elif name == "ReplaceDocumentText":
        path = root / "report.docx"
        _word(path)
        args = {"find": "old", "replace": "new"}
    elif name == "EditPdf":
        from .test_verified_pdf_writers import _pdf

        path = root / "report.pdf"
        _pdf(path, ["one", "two"])
        args = {"ops": [{"op": "properties", "title": "Revised"}]}
    elif name == "WritePdf":
        path = root / "report.pdf"
        tools[name](path.name, "old")
    else:
        path.write_bytes(b"old")
    if name == "CopyFile":
        (root / "source.txt").write_bytes(b"new")
        args = {"source": "source.txt", "destination": path.name, "overwrite": True}
    else:
        args["path"] = path.name
    if name == "Write":
        tools["Read"](path.name)
    original = path.read_bytes()
    with known_request(state, "chat", "one").bind(), file_history.track(name):
        tools[name](**args)
    assert path.read_bytes() != original
    [row] = rows(state)
    assert row[7] == original and row[3] == hashlib.sha256(original).hexdigest()
    assert row[4] == row[5] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert row[6] == "kept, not proven"
    assert hashlib.sha256(row[7]).hexdigest() == row[3]
    with sqlite3.connect(state / "file-history" / "file-history.sqlite") as db:
        assert db.execute("SELECT reason FROM saves").fetchone() == ("displacement unproven",)


@pytest.mark.parametrize("after", [False, True])
def test_interruption_at_swap_never_reports_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, after: bool
) -> None:
    from coscribe.tools import _file_locks

    root = tmp_path / "workspace"
    tools = _conversation(root, "chat")
    state = tmp_path / "state"
    state.mkdir(exist_ok=True)
    target = root / "note.txt"
    target.write_bytes(b"old")
    tools["Read"](target.name)
    replace = _file_locks.replace_with_retry

    def stop(stage: Path, dest: Path) -> None:
        [record] = rows(state)
        assert record[5:] == (None, "prepared", b"old")
        if after:
            replace(stage, dest)
        raise OSError("interrupted")

    monkeypatch.setattr(_file_locks, "replace_with_retry", stop)
    with known_request(state, "chat", "one").bind(), file_history.track("Write"):
        with pytest.raises(OSError, match="interrupted"):
            tools["Write"](target.name, "new")
    assert target.read_bytes() == (b"new" if after else b"old")
    [record] = rows(state)
    assert record[6:] == ("uncertain" if after else "not changed", b"old")
    assert record[5] == record[4 if after else 3]


def test_external_change_during_history_is_preserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib

    from coscribe.tools import _document_commit

    state = tmp_path / "state"
    state.mkdir()
    target = tmp_path / "note.txt"
    target.write_bytes(b"old")
    prepare = file_history._prepare

    def concurrent(*args):
        result = prepare(*args)
        target.write_bytes(b"external")
        return result

    monkeypatch.setattr(file_history, "_prepare", concurrent)
    with known_request(state, "chat", "one").bind(), file_history.track("Write"):
        with pytest.raises(ValueError, match="changed"):
            _document_commit.publish_file(
                target,
                lambda draft: draft.write_bytes(b"new"),
                expected=hashlib.sha256(b"old").digest(),
            )
    assert target.read_bytes() == b"external"
    assert rows(state)[0][6:] == ("conflict", b"old")


async def test_background_writer_keeps_original_request(tmp_path: Path) -> None:
    import asyncio

    from langchain_core.messages import AIMessage

    from .test_subagent_tasks import (
        FakeToolCallingChatModel,
        SubAgentTaskStore,
        _call,
        _host,
        _wait_for_status,
        build_delegation_tools,
    )

    state = tmp_path / "state"
    tools = _conversation(tmp_path / "workspace", "thread-1")
    later = asyncio.Event()

    async def approve(request, task):
        await later.wait()
        return {"type": "approve"}

    ids = []
    with known_request(state, "thread-1", "first").bind():
        for filename in ("child.txt", "second.txt"):
            model = FakeToolCallingChatModel(
                responses=[
                    AIMessage(
                        content="", tool_calls=[_call("Write", {"path": filename, "content": "hi"})]
                    ),
                    AIMessage(content="done"),
                ]
            )
            [spawn] = build_delegation_tools(_host(state, model, decide=approve), [tools["Write"]])
            started = await spawn(
                description="write",
                prompt="write hi",
                tool_names="Write",
                required_write_tool="Write",
                run_in_background=True,
            )
            ids.append(started["task_id"])
    assert len(set(ids)) == 2
    with known_request(state, "thread-1", "later").bind():
        later.set()
        for task_id in ids:
            await _wait_for_status(SubAgentTaskStore(state), task_id, "succeeded")
    records = rows(state)
    assert len(records) == 2
    assert {Path(r[2]).name for r in records} == {"child.txt", "second.txt"}
    for record in records:
        assert record[:2] == ("thread-1", "first")
        assert record[3] is None and record[4] == record[5] and record[6] == "kept, not proven"
        assert Path(record[2]).read_bytes() == b"hi"


def test_each_registered_writer_has_a_coverage_decision() -> None:
    # The live registration test pins these snapshots, including their risk category.
    writers = {
        p.stem
        for p in Path(__file__).with_name("tool_schemas").glob("*.txt")
        if p.name != "_system_prompt.txt"
        if not p.read_text(encoding="utf-8").splitlines()[2].startswith("READ ")
    }
    # Only a staged publication by an ordinary tool in an owned chat counts. A child
    # inherits that rule. No inferred coverage for panel edits, plugins or scheduled jobs.
    later = set(
        """
        MoveFile DeleteFile ConvertFile RunCommandInBackground RunNode RunPython
        RunScriptInBackground
    """.split()
    )
    decks = set(
        """
        AddAnimation AddAudio AddFormula AddIcon AddLink AddShape AddShapeEffect AddSlideChart
        AddSlideImage AddTextBackdrop AddVideo BuildPresentation CopyShapeFormat CropImage
        DeleteShape DeleteSlide DuplicateSlide EditShape EditSlideText EditSlideXml EditTableCell
        EditTableCells EditThemeColors ExtractTemplate FillTemplate MergeTableCells MoveSlide
        RecolorIcon ReplaceImage SetSlideBackground SetSpeakerNotes SetTransition WritePresentation
    """.split()
    )
    outside = set(
        """
        AnswerDialog CancelWakeUp Click ClickAt CreateScheduledTask DeleteScheduledTask
        DownloadImage Drag EditScheduledTask FillForm HttpRequest PageSteps Paste PauseScheduledTask
        PressKey ResumeScheduledTask RunPageScript SaveConnectorFile SaveDesignSystem SavePageAsPdf
        SaveTable SelectOption SendToConversation SignalEvent TestWorkflow Type UploadFile
        Wait WaitForEvent WaitUntil
    """.split()
    )
    # UseTool delegates to the selected writer. ToolSearch only describes tools.
    excluded = later | decks | outside | {"UseTool", "ToolSearch"}
    assert file_history.ORDINARY.isdisjoint(excluded)
    assert writers == file_history.ORDINARY | excluded


def test_external_swap_after_last_check_is_not_a_verified_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import _file_locks

    state = tmp_path / "state"
    state.mkdir()
    tools = _conversation(tmp_path / "workspace", "chat")
    path = tmp_path / "workspace" / "note.txt"
    path.write_bytes(b"first")
    tools["Read"](path.name)
    swap = _file_locks.replace_with_retry

    def race(stage: Path, target: Path) -> None:
        other = tmp_path / "another-save"
        other.write_bytes(b"external")
        other.replace(target)
        swap(stage, target)

    monkeypatch.setattr(_file_locks, "replace_with_retry", race)
    with known_request(state, "chat", "one").bind(), file_history.track("Write") as c:
        tools["Write"](path.name, "new")
    [record] = rows(state)
    assert record[6:] == ("kept, not proven", b"first")
    assert c.saved and not c.uncovered
    import sqlite3

    with sqlite3.connect(state / "file-history" / "file-history.sqlite") as db:
        assert db.execute("SELECT reason FROM saves").fetchone() == ("displacement unproven",)
    assert record[4] == record[5] and path.read_bytes() == b"new"


@pytest.mark.parametrize("result", ["mixed", "error", "raised", "no change", "unavailable"])
def test_tool_outcome_is_separate_from_publication(
    tmp_path: Path, result: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    from langchain_core.messages import ToolMessage

    from coscribe.runtime import ToolMetadata
    from coscribe.runtime_lg.effects import RecordedEffects
    from coscribe.tools._document_commit import publish_file

    from .test_effect_receipts import _request

    state = tmp_path / "state"
    request = _request()
    request.tool_call["name"] = "Write"
    gate = RecordedEffects(state, {"Write": ToolMetadata(risk_category="WRITE_LOCAL")})
    first = tmp_path / "one"
    second = tmp_path / "two"
    second.write_bytes(b"unchanged")

    if result == "unavailable":
        monkeypatch.setattr(file_history, "free", lambda _: 0)

    def handler(call):
        if result != "no change":
            publish_file(first, lambda draft: draft.write_bytes(b"new"), create_only=True)
        if result == "mixed":
            publish_file(second, lambda draft: draft.write_bytes(b"unchanged"))
        if result == "raised":
            raise ValueError("confirmation failed")
        return ToolMessage(
            content="{}", tool_call_id="c1", status="success" if result == "mixed" else "error"
        )

    with known_request(state, "chat", "one").bind():
        if result == "raised":
            with pytest.raises(ValueError, match="confirmation failed"):
                gate.invoke(request, handler)
        else:
            reply = gate.invoke(request, handler)
            if result in {"mixed", "unavailable", "error"}:
                assert "File history may be incomplete" in reply.content
            if result == "mixed":
                assert "Not covered" in reply.content and "two (not changed" in reply.content
                assert "one (" not in reply.content
            if result == "no change":
                assert reply.content == "{}"
    if result == "unavailable":
        assert first.read_bytes() == b"new" and not file_history.exists(state)
        return
    if result == "no change":
        assert not first.exists() and not file_history.exists(state)
        return
    with sqlite3.connect(state / "file-history" / "file-history.sqlite") as db:
        evidence = db.execute("SELECT status,tool_outcome FROM saves ORDER BY id").fetchall()
    assert first.read_bytes() == b"new" and second.read_bytes() == b"unchanged"
    if result == "mixed":
        assert evidence == [("kept, not proven", "success"), ("not changed", "success")]
    else:
        assert evidence == [("kept, not proven", "error")]


def test_fallback_uses_ordinary_save_without_volume_capabilities(tmp_path, monkeypatch):
    """All volumes take this path, including network and FAT volumes. No volume probe."""
    import errno
    import sqlite3

    from coscribe.tools import _document_commit, _file_locks

    root = tmp_path / "state"
    root.mkdir()
    target = tmp_path / "report.txt"
    target.write_bytes(b"original")
    ordinary = _file_locks.replace_with_retry
    calls = []

    def publish(stage, dest):
        calls.append(dest)
        ordinary(stage, dest)

    monkeypatch.setattr(_file_locks, "replace_with_retry", publish)
    with known_request(root, "chat", "one").bind(), file_history.track("Write"):
        _document_commit.publish_file(target, lambda draft: draft.write_bytes(b"first"))
        with sqlite3.connect(root / "file-history" / "file-history.sqlite") as db:
            assert db.execute("SELECT status, reason FROM saves").fetchall() == [
                ("kept, not proven", "displacement unproven")
            ]

    def unsupported(*args):
        raise OSError(errno.ENOTSUP, "history not supported")

    monkeypatch.setattr(file_history, "_store", unsupported)
    with known_request(root, "chat", "two").bind(), file_history.track("Write") as c:
        _document_commit.publish_file(target, lambda draft: draft.write_bytes(b"second"))
    assert calls == [target, target]
    assert target.read_bytes() == b"second"
    assert c.uncovered and not c.saved
    assert len(rows(root)) == 1


def test_internal_atomic_writes_do_not_count_as_main_publication(tmp_path: Path) -> None:
    from coscribe.tools._file_locks import write_atomically

    owner = known_request(tmp_path / "state", "chat", "one")
    with owner.bind(), file_history.track("WriteDocument") as coverage:
        write_atomically(tmp_path / "companion", lambda draft: draft.write_bytes(b"metadata"))
    assert not coverage.saved and not coverage.rows and not file_history.exists(owner.state)
