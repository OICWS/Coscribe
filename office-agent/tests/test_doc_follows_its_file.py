"""A Doc keeps its own pictures, comments and versions when it is renamed, copied or replaced."""

from __future__ import annotations

import contextlib
import io
import os
import re
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from coscribe_dashboard import dashboard_folder
from docx import Document
from PIL import Image

from coscribe.conversation.artifact_files import copy_file as duplicate
from coscribe.conversation.artifact_files import rename_file
from coscribe.tools import doc_body, docx_from_doc
from coscribe.tools.document_files import copy_document, move_document
from coscribe.tools.files import build_file_tools
from coscribe.tools.office.doc import (
    add_doc_asset,
    add_doc_comment,
    read_doc_asset,
    read_doc_file,
    save_doc_edits,
)

HEAD = "---\ncoscribe: doc\n---\n\n"


def _png() -> bytes:
    data = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(data, "PNG")
    return data.getvalue()


NAMES = [
    "plan",
    "Budget Final",
    "Terms) final",
    "Terms (final)",
    "Harbor%20Desk",
    "100% R&D",
    "预算 图",
]
SPELLED = {
    "in brackets": lambda src: "<" + re.sub(r"([<>\\])", r"\\\1", src) + ">",
    "encoded": lambda src: re.sub("[ ()%]", lambda m: f"%{ord(m[0]):02X}", src),
    "as it is": lambda src: src,
}


def _doc(folder: Path, name: str, spelling: str, text: str = "Doc") -> Path:
    path = folder / f"{name}.md"
    path.write_text(HEAD + text + "\n", encoding="utf-8")
    src = SPELLED[spelling](add_doc_asset(path, "a.png", _png())["src"])
    path.write_text(f"{HEAD}{text}\n\n![Mark]({src})\n\nSaid `{src}`.\n", encoding="utf-8")
    return path


def _pictures(path: Path) -> int:
    def picture(src: str) -> bytes | None:
        asset = read_doc_asset(path, src)
        return asset[0] if asset else None

    return len(Document(io.BytesIO(docx_from_doc(doc_body(path, picture=picture)))).inline_shapes)


@pytest.mark.parametrize("spelling", SPELLED)
@pytest.mark.parametrize("name", NAMES)
def test_a_picture_shows_whatever_the_doc_is_called_and_follows_it(
    tmp_path: Path, name: str, spelling: str
) -> None:
    path = _doc(tmp_path, name, spelling)
    said = path.read_text(encoding="utf-8").rpartition("Said ")[2]
    assert _pictures(path) == 1
    copy = duplicate(path)
    assert _pictures(copy) == 1
    for new in NAMES:
        path = rename_file(path, f"new {new}")
        assert _pictures(path) == 1, new
        assert path.read_text(encoding="utf-8").rpartition("Said ")[2] == said
    # The copy's picture is its own.
    (path.with_suffix(".doc") / "assets" / "a.png").unlink()
    assert (_pictures(path), _pictures(copy)) == (0, 1)


def _tools(root: Path) -> dict[str, object]:
    return {tool.__name__: tool for tool in build_file_tools(root)}


def _with_history(folder: Path, name: str, text: str) -> Path:
    path = _doc(folder, name, "in brackets", text)
    add_doc_comment(path, block=0, text="Approved", author="Reader", sent=False)
    edit = {"op": "replace", "index": 0, "expected": text, "text": text + "!"}
    save_doc_edits(path, read_doc_file(path)["version"], [edit])
    return path


@pytest.mark.parametrize("source", ["never opened", "with a picture", "not a Doc"])
@pytest.mark.parametrize("how", ["move", "copy"])
def test_a_document_that_replaces_a_doc_has_only_its_own_records(
    tmp_path: Path, how: str, source: str
) -> None:
    old = _with_history(tmp_path, "plan", "Printer repair")
    if source == "with a picture":
        new = _doc(tmp_path, "orders", "in brackets", "Forklifts")
    else:
        new = tmp_path / "orders.md"
        new.write_text(("" if source == "not a Doc" else HEAD) + "Forklifts\n")
    if how == "move":
        move_document(new, old, overwrite=True)
    else:
        name = next(n for n in _tools(tmp_path) if n.lower().replace("_", "") == "copyfile")
        _tools(tmp_path)[name](source="orders.md", destination="plan.md", overwrite=True)
        assert new.is_file()
    assert "Forklifts" in old.read_text()
    side = old.with_suffix(".doc")
    assert not (side / "comments.json").exists() and not (side / "versions").exists()
    if source != "not a Doc":
        assert _pictures(old) == (source == "with a picture")
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".coscribe")] == []


@pytest.mark.parametrize("spelling", ["the same path", "a link to it"])
@pytest.mark.parametrize("how", ["move", "copy"])
def test_a_doc_put_onto_itself_keeps_everything_it_has(
    tmp_path: Path, how: str, spelling: str
) -> None:
    doc = _with_history(tmp_path, "plan", "Printer repair")
    target = doc
    if spelling == "a link to it":
        target = tmp_path / "other.md"
        os.link(doc, target)
        shutil.copytree(doc.with_suffix(".doc"), target.with_suffix(".doc"))
    folders = [doc.with_suffix(".doc"), target.with_suffix(".doc")]
    before = {p: p.read_bytes() for f in folders for p in f.rglob("*") if p.is_file()}
    with contextlib.suppress(ValueError, OSError):
        if how == "move":
            move_document(doc, target, overwrite=True)
        else:
            copy_document(doc, target, None)
    kept = {p.name for p in target.with_suffix(".doc").rglob("*") if p.is_file()}
    assert {p.name for p in before} == kept
    assert _pictures(target) == 1 or spelling == "a link to it"


@pytest.mark.parametrize("how", ["move", "copy"])
def test_a_file_in_a_docs_own_folder_does_not_replace_the_doc(tmp_path: Path, how: str) -> None:
    doc = _with_history(tmp_path, "plan", "Printer repair")
    inside = doc.with_suffix(".doc") / "notes.md"
    inside.write_text(HEAD + "Notes\n")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    with pytest.raises(ValueError, match="in the folder of the document"):
        if how == "move":
            move_document(inside, doc, overwrite=True)
        else:
            copy_document(inside, doc, None)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


def test_a_failed_replace_leaves_both_documents_as_they_were(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _with_history(tmp_path, "plan", "Printer repair")
    new = tmp_path / "orders.md"
    new.write_text(HEAD + "Forklifts\n")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    def refuse(source: Path, target: Path) -> None:
        raise OSError("no")

    with pytest.raises(OSError, match="no"):
        move_document(new, old, overwrite=True, on_move=refuse)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


def test_a_doc_does_not_take_over_a_folder_another_doc_left(tmp_path: Path) -> None:
    old = _with_history(tmp_path, "plan", "Printer repair")
    old.unlink()
    new = tmp_path / "orders.md"
    new.write_text(HEAD + "Forklifts\n")
    with pytest.raises(FileExistsError):
        move_document(new, old)
    assert new.is_file()


def _nested_with_pictures(folder: Path) -> tuple[Path, Path]:
    outer = _with_history(folder, "plan", "Printer repair")
    return _doc(outer.with_suffix(".doc"), "nested", "in brackets", "Notes"), outer


def _over_a_word_file(folder: Path) -> tuple[Path, Path]:
    (folder / "plan.md").write_text("Notes\n")
    (folder / "plan.doc").write_bytes(b"\xd0\xcf\x11\xe0 an old Word document")
    return _doc(folder, "orders", "in brackets"), folder / "plan.md"


def _over_a_folder_of_other_files(folder: Path) -> tuple[Path, Path]:
    (folder / "plan.md").write_text("Notes\n")
    (folder / "plan.doc").mkdir()
    (folder / "plan.doc" / "budget.xlsx").write_bytes(b"budget")
    return _doc(folder, "orders", "in brackets"), folder / "plan.md"


def _into_its_own_folder(folder: Path) -> tuple[Path, Path]:
    doc = _with_history(folder, "plan", "Printer repair")
    return doc, doc.with_suffix(".doc") / "copy.md"


def _beside_a_folder_left_behind(folder: Path) -> tuple[Path, Path]:
    _with_history(folder, "plan", "Printer repair").unlink()
    (folder / "orders.md").write_text(HEAD + "Forklifts\n")
    return folder / "orders.md", folder / "plan.md"


@pytest.mark.parametrize("how", ["move", "copy"])
@pytest.mark.parametrize(
    "case",
    [
        _nested_with_pictures,
        _over_a_word_file,
        _over_a_folder_of_other_files,
        _into_its_own_folder,
        _beside_a_folder_left_behind,
    ],
)
def test_replacing_a_document_takes_nothing_but_its_own_folder(
    tmp_path: Path, case: Callable[[Path], tuple[Path, Path]], how: str
) -> None:
    source, target = case(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    with pytest.raises((ValueError, FileExistsError)):
        if how == "move":
            move_document(source, target, overwrite=True)
        else:
            copy_document(source, target, None)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("how", ["move", "copy"])
@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("sales.html", "sales.htm"),
        ("notes.txt", "sales.html"),
        ("orders.html", "sales.html"),
        ("sales.html", "archive.html"),
    ],
)
def test_two_reports_that_share_a_folder_keep_it(
    tmp_path: Path, source: str, target: str, how: str
) -> None:
    for name in ("sales.html", "sales.htm", "orders.html"):
        page = tmp_path / name
        page.write_text('<head><meta name="coscribe" content="dashboard"></head>')
        dashboard_folder(page).mkdir(exist_ok=True)
        (dashboard_folder(page) / "data.json").write_text(page.stem)
    (tmp_path / "notes.txt").write_text("Notes")
    with contextlib.suppress(ValueError, OSError):
        if how == "move":
            move_document(tmp_path / source, tmp_path / target, overwrite=True)
        else:
            copy_document(tmp_path / source, tmp_path / target, None)
    assert (tmp_path / "sales.dashboard" / "data.json").read_text() == "sales"
