"""One reservation for a document, its assets and both names (#1381)."""

import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from coscribe.conversation import rename_file
from coscribe.tools.files import FileToolkit
from coscribe.tools.office.doc import files, read_doc_file, save_doc_edits


def _doc(path: Path, text: str) -> None:
    path.write_text(f"---\ncoscribe: doc\n---\n\n{text}", encoding="utf-8")
    for item in ("assets/one.png", "versions/1.md", "comments.json"):
        file = path.with_suffix(".doc") / item
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode())


def _snapshot(folder: Path) -> dict[Path, bytes]:
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize("cut", ["publish", "cross_volume", "locked"])
def test_failed_move_keeps_both_groups(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str
) -> None:
    source, target = tmp_path / "source.md", tmp_path / "target.md"
    _doc(source, "new")
    _doc(target, "old")
    original = _snapshot(tmp_path)
    move, copy, replace = shutil.move, shutil.copytree, Path.replace

    def publish(src, dst):
        result = move(src, dst)
        if Path(dst) == target:
            raise OSError("publication interrupted")
        return result

    def copy_tree(src, dst, *args, **kwargs):
        copy(src, dst, *args, **kwargs)
        raise OSError("cross-volume copy interrupted")

    def lock(path, dst):
        if path == target:
            raise PermissionError("locked destination")
        return replace(path, dst)

    if cut == "cross_volume":
        monkeypatch.setattr(shutil, "copytree", copy_tree)
    elif cut == "locked":
        monkeypatch.setattr(Path, "replace", lock)
    else:
        monkeypatch.setattr(shutil, "move", publish)
    with pytest.raises(OSError):
        FileToolkit(tmp_path).move_file(source.name, target.name, overwrite=True)
    assert _snapshot(tmp_path) == original


def test_movefile_carries_history_and_assets(tmp_path: Path) -> None:
    source = tmp_path / "draft.md"
    _doc(source, "new")
    original = _snapshot(source.with_suffix(".doc"))
    FileToolkit(tmp_path).move_file(source.name, "out/sent.md")
    assert _snapshot(tmp_path / "out/sent.doc") == original
    assert not source.with_suffix(".doc").exists()


def test_editor_rename_conflicts_with_an_edit_holding_the_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "draft.md"
    _doc(source, "first")
    apply = files.apply_edits

    def while_saving(*args):
        with ThreadPoolExecutor() as pool:
            rename = pool.submit(rename_file, source, "sent")
            with pytest.raises(OSError, match="changed|conflict"):
                rename.result(timeout=5)
        return apply(*args)

    monkeypatch.setattr(files, "apply_edits", while_saving)
    save_doc_edits(
        source,
        read_doc_file(source)["version"],
        [{"op": "replace", "index": 0, "expected": "first", "text": "second"}],
    )
    assert source.read_text(encoding="utf-8").endswith("second")
    assert not (tmp_path / "sent.md").exists()


def test_dashboard_move_carries_its_dataset(tmp_path: Path) -> None:
    page = tmp_path / "plot.html"
    page.write_bytes(b'<meta name="coscribe" content="dashboard">')
    page.with_suffix(".dashboard").mkdir()
    (page.with_suffix(".dashboard") / "data.json").write_bytes(b"[]")
    FileToolkit(tmp_path).move_file(page.name, "new.html")
    assert (tmp_path / "new.dashboard/data.json").read_bytes() == b"[]"
