"""A save that fails half way, or lands on a file somebody else changed, leaves that file alone."""

from __future__ import annotations

import base64
import errno
import hashlib
import io
import shutil
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from pptx import Presentation

from coscribe.tools import _document_commit, build_file_tools, build_presentation_tools
from coscribe.tools._document_commit import ReservationBusy, publish_group
from coscribe.tools.web._browser_data import data_tools
from coscribe.tools.web.images import ImageToolkit
from coscribe.web.routes.files import _save_upload

from .test_images_tool import _FakeResponse, _patch_httpx_client


@pytest.fixture
def fill_disk(monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    """From then on every write stores half of its bytes, then reports a full disk."""
    write = Path.write_bytes

    def half(path: Path, data: bytes) -> int:
        write(path, data[: len(data) // 2])
        raise OSError(errno.ENOSPC, "No space left on device")

    def text(path: Path, data: str, encoding: str | None = None, **_: Any) -> int:
        return half(path, data.encode(encoding or "utf-8"))

    def copy(source: str, target: str, **_: Any) -> None:
        half(Path(target), Path(source).read_bytes())

    def fill() -> None:
        monkeypatch.setattr(Path, "write_bytes", half)
        monkeypatch.setattr(Path, "write_text", text)
        monkeypatch.setattr(shutil, "copy2", copy)
        monkeypatch.setattr(shutil, "copy", copy)

    return fill


def _files(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def _file_tools(root: Path) -> dict[str, Any]:
    return {tool.__name__: tool for tool in build_file_tools(root)}


def _png() -> bytes:
    data = io.BytesIO()
    Image.new("RGB", (4, 4)).save(data, format="PNG")
    return data.getvalue()


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("Write", {"path": "a.csv", "content": "new,2\n"}),
        ("Edit", {"path": "a.csv", "old_text": "old", "new_text": "new"}),
        ("MultiEdit", {"path": "a.csv", "edits": [{"old_text": "old", "new_text": "new"}]}),
        ("CopyFile", {"source": "b.txt", "destination": "a.csv", "overwrite": True}),
        ("Write", {"path": "c.txt", "content": "a new file"}),
        ("CopyFile", {"source": "b.txt", "destination": "c.txt"}),
    ],
)
def test_a_failed_text_save_or_copy_changes_nothing(
    tmp_path: Path, fill_disk: Callable[[], None], tool: str, arguments: dict[str, Any]
) -> None:
    tools = _file_tools(tmp_path)
    tools["Write"](path="a.csv", content="old,1\n")
    tools["Write"](path="b.txt", content="source")
    before = _files(tmp_path)
    fill_disk()

    with pytest.raises(OSError, match="No space left"):
        tools[tool](**arguments)
    assert _files(tmp_path) == before


def test_copy_does_not_replace_a_file_that_changed_since_it_was_read(tmp_path: Path) -> None:
    tools = _file_tools(tmp_path)
    tools["Write"](path="mine.txt", content="mine")
    tools["Write"](path="shared.txt", content="old")
    (tmp_path / "shared.txt").write_text("saved by someone else")

    with pytest.raises(ValueError, match="changed since"):
        tools["CopyFile"](source="mine.txt", destination="shared.txt", overwrite=True)
    assert (tmp_path / "shared.txt").read_text() == "saved by someone else"

    tools["Read"](path="shared.txt")
    result = tools["CopyFile"](source="mine.txt", destination="shared.txt", overwrite=True)
    digest = hashlib.sha256(b"mine").hexdigest()
    assert result["receipt"] == {"source_sha256": digest, "output_sha256": digest}


@pytest.mark.parametrize("changed", ["mine.txt", "shared.txt"])
def test_copy_stops_when_either_file_changes_during_the_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, changed: str
) -> None:
    tools = _file_tools(tmp_path)
    tools["Write"](path="mine.txt", content="mine")
    tools["Write"](path="shared.txt", content="old")
    copy = shutil.copy2

    def raced(source: str, target: str) -> None:
        (tmp_path / changed).write_text("saved by someone else")
        copy(source, target)

    monkeypatch.setattr(shutil, "copy2", raced)
    with pytest.raises(ValueError, match="changed while"):
        tools["CopyFile"](source="mine.txt", destination="shared.txt", overwrite=True)
    kept = {"mine.txt": b"mine", "shared.txt": b"old", changed: b"saved by someone else"}
    assert _files(tmp_path) == kept


def test_copy_refuses_a_folder_as_the_destination(tmp_path: Path) -> None:
    tools = _file_tools(tmp_path)
    tools["Write"](path="mine.txt", content="mine")
    (tmp_path / "folder").mkdir()
    with pytest.raises(ValueError, match="is a directory"):
        tools["CopyFile"](source="mine.txt", destination="folder", overwrite=True)
    assert not any((tmp_path / "folder").iterdir())


def test_a_failed_image_download_keeps_the_picture_it_would_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fill_disk: Callable[[], None]
) -> None:
    (tmp_path / "logo.png").write_bytes(b"the original logo")
    _patch_httpx_client(monkeypatch, _FakeResponse(_png()))
    fill_disk()
    with pytest.raises(OSError, match="No space left"):
        ImageToolkit(tmp_path).download_image("https://example.com/a.png", "logo.png")
    assert _files(tmp_path) == {"logo.png": b"the original logo"}


@pytest.mark.parametrize("existing", [True, False])
def test_an_image_download_keeps_a_file_saved_while_it_ran(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, existing: bool
) -> None:
    logo = tmp_path / "logo.png"
    if existing:
        logo.write_bytes(b"old")

    class Slow(_FakeResponse):
        def iter_bytes(self, chunk_size: int) -> Any:
            logo.write_bytes(b"saved by someone else")
            return super().iter_bytes(chunk_size)

    _patch_httpx_client(monkeypatch, Slow(_png()))
    with pytest.raises(ValueError, match="changed while|created while"):
        ImageToolkit(tmp_path).download_image("https://example.com/a.png", "logo.png")
    assert _files(tmp_path) == {"logo.png": b"saved by someone else"}


def _page_tools(root: Path, before_reply: Callable[[], object] = lambda: None) -> dict[str, Any]:
    def call(op: str, *_: Any, **__: Any) -> dict[str, Any]:
        before_reply()
        if op == "save_pdf":
            return {"pdf": base64.b64encode(b"%PDF-1.7").decode()}
        return {"header": ["Name"], "rows": [["Ann"]]}

    from coscribe.tools import WorkspaceScope

    return data_tools(call, WorkspaceScope(root))


@pytest.mark.parametrize(("tool", "name"), [("SaveTable", "p.csv"), ("SavePageAsPdf", "p.pdf")])
def test_a_page_saved_under_a_name_taken_meanwhile_gets_its_own(
    tmp_path: Path, tool: str, name: str
) -> None:
    taken = tmp_path / name
    tools = _page_tools(tmp_path, lambda: taken.write_bytes(b"saved by someone else"))
    result = tools[tool](path=name)

    assert taken.read_bytes() == b"saved by someone else"
    assert result["file"] == f"{taken.stem} (1){taken.suffix}"
    saved = (tmp_path / result["file"]).read_bytes()
    assert result["receipt"] == {"output_sha256": hashlib.sha256(saved).hexdigest()}


def test_a_failed_page_save_or_upload_leaves_no_partial_file(
    tmp_path: Path, fill_disk: Callable[[], None]
) -> None:
    tools = _page_tools(tmp_path)
    fill_disk()
    for save in (
        lambda: tools["SavePageAsPdf"](path="p.pdf"),
        lambda: tools["SaveTable"](path="p.csv"),
        lambda: _save_upload(tmp_path, "notes.txt", b"attached", pasted=False),
    ):
        with pytest.raises(OSError, match="No space left"):
            save()
    assert _files(tmp_path) == {}


def _template_tools(root: Path) -> Any:
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = "One"
    deck.save(root / "brand.pptx")
    tools = build_presentation_tools(root, custom_templates_dir=root / "templates")
    return next(tool for tool in tools if tool.__name__ == "ExtractTemplate")


@pytest.mark.parametrize("existing", [True, False])
def test_a_failed_template_save_keeps_the_template_it_would_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, existing: bool
) -> None:
    extract = _template_tools(tmp_path)
    arguments = {"source_path": "brand.pptx", "template_id": "acme", "description": "Plain"}
    if existing:
        extract(name="Old name", **arguments)
        (tmp_path / "templates/acme/template.pptx").write_bytes(b"the earlier deck")
    before = _files(tmp_path)
    write = Path.write_bytes

    def full_after_the_deck(path: Path, data: bytes) -> int:
        if data.startswith(b"id: acme"):
            write(path, data[:4])
            raise OSError(errno.ENOSPC, "No space left on device")
        return write(path, data)

    monkeypatch.setattr(Path, "write_bytes", full_after_the_deck)
    monkeypatch.setattr(
        Path, "write_text", lambda path, data, **_: full_after_the_deck(path, data.encode())
    )
    with pytest.raises(OSError, match="No space left"):
        extract(name="New name", overwrite=True, **arguments)
    assert _files(tmp_path) == before
    assert (tmp_path / "templates/acme").exists() is existing


def test_a_failed_template_save_is_undone_on_a_full_disk_before_another_can_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fill_disk: Callable[[], None]
) -> None:
    deck, manifest = tmp_path / "template.pptx", tmp_path / "template.yaml"
    deck.write_bytes(b"earlier deck")
    manifest.write_bytes(b"earlier")
    replace, busy = _document_commit.replace_with_retry, []

    def other_save() -> None:
        try:
            publish_group({deck: b"other deck", manifest: b"other"})
        except ReservationBusy:
            busy.append(True)

    def failing(source: Path, target: Path) -> None:
        if target == manifest:
            fill_disk()
            raise OSError(errno.ENOSPC, "No space left on device")
        if source.read_bytes() == b"earlier deck":
            other = threading.Thread(target=other_save)
            other.start()
            other.join()
        replace(source, target)

    monkeypatch.setattr(_document_commit, "replace_with_retry", failing)
    with pytest.raises(OSError, match="No space left"):
        publish_group({deck: b"new deck", manifest: b"new"})
    assert busy == [True]
    assert _files(tmp_path) == {"template.pptx": b"earlier deck", "template.yaml": b"earlier"}


def test_a_name_as_long_as_the_filesystem_allows_can_be_saved(tmp_path: Path) -> None:
    name = "n" * 251 + ".txt"
    tools = _file_tools(tmp_path)
    tools["Write"](path=name, content="one")
    tools["Edit"](path=name, old_text="one", new_text="two")
    assert _files(tmp_path) == {name: b"two"}
