import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import ToolMessage
from openpyxl import Workbook, load_workbook
from pptx import Presentation

from coscribe.config import Settings
from coscribe.coordinator import build_coordinator_agent
from coscribe.runtime import current_agent, get_tool_metadata
from coscribe.runtime_lg.agent import _edit_guard
from coscribe.tools import _what_changed
from coscribe.tools.exec import isolation, node_scripts, scripts

from .web.helpers import _stub_script_env


def _conversation(root: Path, thread: str, *folders: Path) -> dict[str, Callable[..., Any]]:
    settings = Settings(
        workspace_root=root,
        state_dir=root.parent / "state",
        skills_dir=root.parent / "skills",
        extra_writable_dirs=list(folders),
    )
    agent = build_coordinator_agent(settings, thread, extra_folders=folders)
    return {tool.__name__: tool for tool in agent.tools}


@pytest.fixture(autouse=True)
def _interpreters(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_script_env(monkeypatch)
    monkeypatch.setattr(node_scripts, "ensure_node_env", lambda state: state)


@pytest.fixture
def unisolated(monkeypatch: pytest.MonkeyPatch) -> None:
    # Witnesses on an ordinary overwrite only apply outside isolation. Windows
    # refuses these writes before they can produce an output to observe.
    for module in (scripts, node_scripts):
        monkeypatch.setattr(module, "for_scripts", lambda *a, **kw: None)


def test_revision_scripts_and_isolation_use_the_same_python(tmp_path: Path) -> None:
    venv = tmp_path / "script-env"
    python = scripts.venv_python(venv)
    assert isolation.venv_python(venv) == python
    assert Path(sys.base_prefix) in isolation.venv_runtime(venv)


def _cells(value: str | int) -> list[dict[str, Any]]:
    return [{"sheet": "Sheet", "at": "A1", "rows": [[value]]}]


def test_deck_requires_reread_after_another_save(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    a, b = _conversation(root, "a"), _conversation(root, "b")
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0])
    path = root / "report.pptx"
    deck.save(path)
    a["Read"](path.name)
    b["SetSpeakerNotes"](path.name, 1, "B")
    saved = path.read_bytes()
    with pytest.raises(
        ValueError, match="changed since this conversation read it.*[Rr]ead it again"
    ):
        a["SetSpeakerNotes"](path.name, 1, "A")
    assert path.read_bytes() == saved
    a["Read"](path.name)
    a["SetSpeakerNotes"](path.name, 1, "A")
    assert Presentation(path).slides[0].notes_slide.notes_text_frame.text == "A"


def test_workbook_requires_reread_after_another_save(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    a, b = _conversation(root, "a"), _conversation(root, "b")
    path = root / "report.xlsx"
    Workbook().save(path)
    a["Read"](path.name)
    b["WriteCells"](path.name, _cells("B"), overwrite=True)
    with pytest.raises(
        ValueError, match="changed since this conversation read it.*[Rr]ead it again"
    ):
        a["WriteCells"](path.name, _cells("A"), overwrite=True)
    assert "B" in a["Read"](path.name)
    a["WriteCells"](path.name, _cells("A"), overwrite=True)
    assert load_workbook(path).active["A1"].value == "A"


def test_first_write_needs_no_read_and_records_the_save(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    a, b = _conversation(root, "a"), _conversation(root, "b")
    Workbook().save(root / "report.xlsx")
    a["WriteCells"]("report.xlsx", _cells("first"), overwrite=True)
    a["WriteCells"]("report.xlsx", _cells("second"), overwrite=True)
    b["WriteCells"]("report.xlsx", _cells("other"), overwrite=True)
    with pytest.raises(ValueError, match="[Rr]ead it again"):
        a["WriteCells"]("report.xlsx", _cells("stale"), overwrite=True)


@pytest.mark.usefixtures("unisolated")
def test_run_python_refreshes_only_its_own_workbook_revision(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    a, b = _conversation(root, "a"), _conversation(root, "b")
    path = root / "report.xlsx"
    Workbook().save(path)
    a["Read"](path.name)
    b["Read"](path.name)
    result = a["RunPython"](
        "from openpyxl import load_workbook\n"
        "book = load_workbook('report.xlsx')\n"
        "book.active['B1'] = 'script'\n"
        "book.save('report.xlsx')",
        "Write B1",
    )
    assert result["exit_code"] == 0, result
    assert result["files_written"] == [path.name]
    with pytest.raises(ValueError, match="[Rr]ead it again"):
        b["WriteCells"](path.name, _cells("stale"), overwrite=True)
    a["WriteCells"](path.name, _cells("A"), overwrite=True)
    assert load_workbook(path).active["B1"].value == "script"


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is unavailable")
@pytest.mark.parametrize(
    "restriction",
    [
        "",
        "fs.realpathSync.native = () => { throw new Error('attributes unavailable') }",
        # The Windows runner uses about 160 characters for the invocation directory.
        """const open = fs.openSync
        fs.openSync = (name, ...args) => {
            if (require('path').basename(name).length >= 99) throw new Error('long name')
            return open(name, ...args)
        }""",
    ],
    ids=["ordinary", "no-native-lookup", "long-scratch-path"],
)
@pytest.mark.usefixtures("unisolated")
def test_run_node_refreshes_the_deck_after_a_specialized_read(
    tmp_path: Path, restriction: str
) -> None:
    root = tmp_path / "workspace"
    tools = _conversation(root, "a")
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[0])
    deck.save(root / "report.pptx")
    tools["ListShapes"]("report.pptx", 1)
    slide.shapes.title.text = "Updated"
    deck.save(root / "updated.pptx")
    result = tools["RunNode"](
        f"const fs = require('fs')\n{restriction}\nfs.copyFileSync('updated.pptx', 'report.pptx')",
        "Replace the report",
    )
    assert result["exit_code"] == 0, result
    assert result["files_written"] == ["report.pptx"]
    tools["SetSpeakerNotes"]("report.pptx", 1, "A")
    assert Presentation(root / "report.pptx").slides[0].shapes.title.text == "Updated"


_LANGUAGES = [
    "RunPython",
    pytest.param("RunNode", marks=pytest.mark.skipif(not shutil.which("node"), reason="no Node")),
]


def _save(runner: str, path: Path) -> str:
    if runner == "RunNode":
        return f"require('fs').copyFileSync('updated.xlsx', {str(path)!r})"
    return f"from openpyxl import load_workbook\nload_workbook('updated.xlsx').save({str(path)!r})"


@pytest.mark.parametrize("runner", _LANGUAGES)
@pytest.mark.parametrize("when", ["before", "during", "after", "replaced"])
@pytest.mark.usefixtures("unisolated")
def test_scans_cannot_establish_a_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, runner: str, when: str
) -> None:
    root = tmp_path / "workspace"
    a, b = _conversation(root, "a"), _conversation(root, "b")
    path = root / "report.xlsx"
    book = Workbook()
    book.active["A1"] = 100
    book.save(path)
    book.active["A1"] = 110
    book.save(root / "updated.xlsx")
    a["Read"](path.name)
    if when != "replaced":
        b["Read"](path.name)

    def save() -> None:
        b["WriteCells"](path.name, _cells(120), overwrite=True)

    module = scripts if runner == "RunPython" else node_scripts
    scan = _what_changed.with_files_written

    def during(*args: Any) -> Any:
        if when in {"during", "replaced"}:
            save()
        return scan(*args)

    monkeypatch.setattr(_what_changed, "with_files_written", during)
    if when == "before":
        save()
    code = "print(7)" if runner == "RunPython" else "console.log(7)"
    result = a[runner](_save(runner, path) if when == "replaced" else code, "Test attribution")
    assert result["exit_code"] == 0, result
    if when == "after":
        save()
    if when == "during":
        assert result["files_written"] == [path.name]
    proposed = _cells(90)
    with pytest.raises(ValueError, match="[Rr]ead it again"):
        a["WriteCells"](path.name, proposed, overwrite=True)
    assert load_workbook(path).active["A1"].value == 120
    assert "120" in a["Read"](path.name)
    a["WriteCells"](path.name, proposed, overwrite=True)
    assert load_workbook(path).active["A1"].value == 90


@pytest.mark.parametrize("runner", _LANGUAGES)
@pytest.mark.parametrize("failure", [False, True])
def test_known_script_output_in_an_added_folder(tmp_path: Path, runner: str, failure: bool) -> None:
    root, folder = tmp_path / "workspace", tmp_path / "数据"
    folder.mkdir()
    tools = _conversation(root, "a", folder)
    path = folder / "Q1.xlsx"
    book = Workbook()
    book.save(path)
    book.active["B1"] = "output"
    book.save(root / "updated.xlsx")
    guard = _edit_guard(lambda name: root / name, list(tools.values()))

    def call(name: str, **args: Any) -> ToolMessage:
        request = SimpleNamespace(tool_call={"id": "c", "name": name, "args": args})

        def handle(_: Any) -> ToolMessage:
            result = tools[name](**args)
            if name == runner:
                assert bool(result["exit_code"]) == failure, result
                assert not result.get("files_written")
            return ToolMessage(content="ok", tool_call_id="c")

        return guard.wrap_tool_call(request, handle)

    call("Read", path=str(path))
    code = _save(runner, path)
    if failure:
        code += "\nraise RuntimeError()" if runner == "RunPython" else "\nthrow new Error()"
    call(runner, script=code, description="Save workbook")
    assert load_workbook(path).active["B1"].value == "output"
    written = call("WriteCells", path=str(path), blocks=_cells(42), overwrite=True)
    assert written.status == ("error" if failure else "success")
    assert load_workbook(path).active["A1"].value == (None if failure else 42)


def test_peer_saves_between_middleware_and_tool(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    a, b = _conversation(root, "a"), _conversation(root, "b")
    guard = _edit_guard(lambda name: root / name, list(a.values()))
    path = root / "report.xlsx"
    Workbook().save(path)
    a["Read"](path.name)
    args = {"path": path.name, "blocks": _cells(90), "overwrite": True}
    request = SimpleNamespace(tool_call={"id": "c", "name": "WriteCells", "args": args})

    def after_check(_: Any) -> None:
        b["WriteCells"](path.name, _cells(120), overwrite=True)
        a["WriteCells"](**args)

    with pytest.raises(ValueError, match="Read it again"):
        guard.wrap_tool_call(request, after_check)
    assert load_workbook(path).active["A1"].value == 120


@pytest.mark.parametrize("suffix", [".xlsx", ".md"])
def test_delegation_cannot_advance_a_parent_read(tmp_path: Path, suffix: str) -> None:
    tools = _conversation(tmp_path / "workspace", "shared")
    path = tmp_path / "workspace" / f"report{suffix}"

    def save(text: str) -> None:
        if suffix == ".xlsx":
            tools["WriteCells"](path.name, _cells(text), overwrite=True)
        else:
            tools["Write"](path.name, text)

    save("original")
    tools["Read"](path.name)
    token = current_agent.set("subagent-test")
    try:
        tools["Read"](path.name)
        save("child")
    finally:
        current_agent.reset(token)
    with pytest.raises(ValueError, match="changed since"):
        save("stale")
    assert "child" in tools["Read"](path.name)


def test_page_rebuild_is_the_writers_new_base_only(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    a, b = _conversation(root, "a"), _conversation(root, "b")
    folder, deck = root / "pages", root / "report.pptx"
    folder.mkdir()
    for title in ("First", "Second"):
        (folder / "1.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">'
            f'<text x="50" y="80" font-size="32">{title}</text></svg>',
            encoding="utf-8",
        )
        assert a["BuildPresentation"](folder.name, deck.name)["ok"]
        if title == "First":
            a["Read"](deck.name)
            b["Read"](deck.name)
    a["SetSpeakerNotes"](deck.name, 1, "Keep")
    saved = deck.read_bytes()
    with pytest.raises(ValueError, match="Read it again"):
        b["BuildPresentation"](folder.name, deck.name, replace_changes=True)
    assert deck.read_bytes() == saved


def test_template_inspection_cannot_observe_a_prospective_output(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    tools = _conversation(root, "a")
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0])
    deck.save(root / "template.pptx")
    target = root / "other.pptx"
    deck.save(target)
    assert "template" in tools["BuildPresentation"]("empty", target.name, template="template.pptx")
    observed = get_tool_metadata(tools["Read"]).observed_revision
    assert observed and observed(target) is None


def test_external_cell_is_preserved_until_a_fresh_read(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    tools = _conversation(root, "a")
    path = root / "report.xlsx"
    Workbook().save(path)
    tools["Read"](path.name)
    book = load_workbook(path)
    book.active["A1"] = "Outside change"
    book.save(path)
    external = path.read_bytes()
    with pytest.raises(ValueError, match="changed since.*Read it again"):
        tools["WriteCells"](path.name, _cells("Stale"), overwrite=True)
    assert path.read_bytes() == external
    assert "Outside change" in tools["Read"](path.name)
    tools["WriteCells"](path.name, [{"sheet": "Sheet", "at": "B1", "rows": [[2]]}])
    saved = load_workbook(path)
    assert (saved.active["A1"].value, saved.active["B1"].value) == ("Outside change", 2)


@pytest.mark.parametrize("runner", _LANGUAGES)
@pytest.mark.parametrize("when", ["before", "during", "after", "own"])
@pytest.mark.usefixtures("unisolated")
def test_word_review_accepts_only_the_script_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, runner: str, when: str
) -> None:
    from docx import Document

    root = tmp_path / "workspace"
    tools = _conversation(root, "a")
    guard = _edit_guard(lambda name: root / name, list(tools.values()))
    path = root / "report.docx"
    doc = Document()
    doc.add_paragraph("Original")
    doc.save(path)
    doc.add_paragraph("Script")
    doc.save(root / "updated.docx")

    def call(name: str, **args: Any) -> ToolMessage:
        request = SimpleNamespace(tool_call={"id": "c", "name": name, "args": args})

        def handle(_: Any) -> ToolMessage:
            result = tools[name](**args)
            if name == runner:
                assert result["exit_code"] == 0, result
            return ToolMessage(content="ok", tool_call_id="c")

        return guard.wrap_tool_call(request, handle)

    call("Read", path=path.name)

    def peer_save() -> None:
        peer = Document(path)
        peer.add_paragraph("Peer")
        peer.save(path)

    module = scripts if runner == "RunPython" else node_scripts
    scan = _what_changed.with_files_written

    def during(*args: Any) -> Any:
        if when == "during":
            peer_save()
        return scan(*args)

    monkeypatch.setattr(_what_changed, "with_files_written", during)
    if when == "before":
        peer_save()
    code = "print(7)" if runner == "RunPython" else "console.log(7)"
    if when == "own":
        code = (
            "from docx import Document\nDocument('updated.docx').save('report.docx')"
            if runner == "RunPython"
            else "require('fs').copyFileSync('updated.docx', 'report.docx')"
        )
    call(runner, script=code, description="Check report")
    if when == "after":
        peer_save()
    before = path.read_bytes()
    change = [{"op": "comment", "on": "Original", "text": "Reviewed"}]
    result = call("EditDocumentReview", path=path.name, operations=change)
    if when != "own":
        assert result.status == "error"
        assert path.read_bytes() == before
        call("Read", path=path.name)
        result = call("EditDocumentReview", path=path.name, operations=change)
    assert result.status == "success"
    assert Document(path).paragraphs[-1].text == ("Script" if when == "own" else "Peer")


@pytest.mark.parametrize("when", ["after_guard", "during_edit"])
def test_word_review_conflicts_with_a_peer_save_after_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, when: str
) -> None:
    from docx import Document

    from coscribe.tools.office.docx import toolkit

    root = tmp_path / "workspace"
    a, b = _conversation(root, "a"), _conversation(root, "b")
    path = root / "report.docx"
    doc = Document()
    doc.add_paragraph("Original")
    doc.save(path)
    a["ReadDocumentReview"](path.name)
    b["Read"](path.name)
    args = {"path": path.name, "operations": [{"op": "comment", "on": "Original", "text": "A"}]}
    guard = _edit_guard(lambda name: root / name, list(a.values()))
    request = SimpleNamespace(tool_call={"id": "c", "name": "EditDocumentReview", "args": args})
    saved = []

    def peer_save() -> None:
        b["EditDocumentReview"](path.name, [{"op": "comment", "on": "Original", "text": "B"}])
        saved.append(path.read_bytes())

    edit = toolkit.edit_review

    def concurrent(*params: Any) -> Any:
        result = edit(*params)
        # The peer replaces the package while the candidate is being prepared.
        monkeypatch.setattr(toolkit, "edit_review", edit)
        peer_save()
        return result

    def after_check(_: Any) -> None:
        if when == "after_guard":
            peer_save()
        else:
            monkeypatch.setattr(toolkit, "edit_review", concurrent)
        a["EditDocumentReview"](**args)

    with pytest.raises(ValueError, match="changed"):
        guard.wrap_tool_call(request, after_check)
    assert saved == [path.read_bytes()]
    assert Document(path).paragraphs[0].text == "Original"
    comments = a["ReadDocumentReview"](path.name)["comments"]
    assert [c["text"] for c in comments] == ["B"]


def test_review_follows_the_same_conversations_word_save(tmp_path: Path) -> None:
    from docx import Document

    root = tmp_path / "workspace"
    tools = _conversation(root, "a")
    path = root / "report.docx"
    doc = Document()
    doc.add_paragraph("Original")
    doc.save(path)
    tools["ReadDocumentReview"](path.name)
    tools["ReplaceDocumentText"](path.name, "Original", "Updated", track_changes=False)
    change = [{"op": "comment", "on": "Updated", "text": "Reviewed"}]
    tools["EditDocumentReview"](path.name, change)
    assert Document(path).paragraphs[0].text == "Updated"
    assert tools["ReadDocumentReview"](path.name)["comments"][0]["text"] == "Reviewed"


@pytest.mark.parametrize("runner", _LANGUAGES)
@pytest.mark.parametrize("fail", [False, True])
@pytest.mark.usefixtures("unisolated")
def test_ordinary_script_reports_existing_documents_without_isolation(
    tmp_path: Path, runner: str, fail: bool
) -> None:
    root = tmp_path / "workspace"
    tools = _conversation(root, "report")
    (root / "docs").mkdir()
    names = ["book.xlsx", "deck.PPTX", "docs/report.docx", "scan.pdf"]
    for name in [*names, "unchanged.pdf"]:
        (root / name).write_bytes(b"old")
    if runner == "RunPython":
        script = f"for path in {[*names, 'new.pdf']!r}: open(path, 'wb').write(b'new')"
        if fail:
            script += "\nraise RuntimeError('after writing')"
    else:
        script = (
            f"for (const path of {[*names, 'new.pdf']!r}) require('fs').writeFileSync(path, 'new');"
        )
        if fail:
            script += "throw Error('after writing');"
    result = tools[runner](script, "Save reports")
    assert result["exit_code"] == int(fail), result
    assert result["files_created"] == ["new.pdf"]
    assert (root / "new.pdf").read_bytes() == b"new"
    assert (root / "unchanged.pdf").read_bytes() == b"old"
    assert result["receipt"] == {"outcome": "unverified", "unverified": names}


@pytest.mark.parametrize("runner", _LANGUAGES)
def test_no_launch_without_all_document_handles(
    tmp_path: Path, runner: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from collections.abc import Iterator
    from contextlib import contextmanager

    root = tmp_path / "workspace"
    tools = _conversation(root, "protection")
    original = root / "report.docx"
    second = root / "scan.pdf"
    original.write_bytes(b"document")
    second.write_bytes(b"scan")
    held = set()

    @contextmanager
    def sharing(path: str) -> Iterator[None]:
        if held:
            raise PermissionError("already open for writing")
        held.add(path)
        try:
            yield
        finally:
            held.remove(path)

    module = scripts if runner == "RunPython" else node_scripts
    monkeypatch.setattr(module, "for_scripts", lambda state, **kw: isolation.Isolation(state))
    monkeypatch.setattr(isolation._appcontainer, "share_read_only", sharing)
    monkeypatch.setattr(isolation, "start", lambda *a: pytest.fail("unprotected launch"))
    with pytest.raises(isolation.IsolationRefused, match="path and scope"):
        tools[runner]("", "Refuse partial protection")
    assert not held
    assert original.read_bytes() == b"document" and second.read_bytes() == b"scan"
