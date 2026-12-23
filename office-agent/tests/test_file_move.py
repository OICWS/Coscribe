"""One reservation for a document, its assets and both names (#1381)."""

import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from coscribe.conversation import rename_file
from coscribe.tools.files import FileToolkit
from coscribe.tools.office.doc import files, read_doc_file, remember_doc_version, save_doc_edits


def _doc(path: Path, text: str, *, editable: bool = False) -> None:
    path.write_text(f"---\ncoscribe: doc\n---\n\n{text}", encoding="utf-8")
    items = ["assets/one.png", "comments.json"]
    if editable:
        remember_doc_version(path, "seen")
    else:
        items.append("versions/1.md")
    for item in items:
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
    _doc(source, "first", editable=True)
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


# A child process that moves a Doc and ends without any cleanup at the moment the move would
# start retiring the source, after every member was published at the destination.
_STOP_BEFORE_RETIRE = """
import os, sys
from pathlib import Path
from coscribe.tools import document_files
from coscribe.tools.files import FileToolkit

root, folder = Path(sys.argv[1]), Path(sys.argv[2])
source = root / "report.md"
retire = document_files._retire

def stop(path, *args, **kwargs):
    if path.name == source.name and os.path.samefile(path.parent, root):
        os._exit(17)
    return retire(path, *args, **kwargs)

document_files._retire = stop
FileToolkit(root, extra_writable=[folder]).move_file(source.name, str(folder / source.name))
os._exit(0)
"""


def _check_stopped_move(root: Path, folder: Path) -> None:
    source = root / "report.md"
    _doc(source, "report")
    before = _snapshot(root)
    stopped = subprocess.run(
        [sys.executable, "-c", _STOP_BEFORE_RETIRE, str(root), str(folder)],
        # The mutation runner loads a scratch source tree without installing it.
        env={**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert stopped.returncode == 17, stopped.stderr
    assert _snapshot(root) == _snapshot(folder) == before

    [stage] = folder.glob(".coscribe-move-*")
    readonly = FileToolkit(root, extra_readable=[folder])
    assert "report.md" in str(readonly.list_files(str(folder)).get("warnings"))
    assert stage.is_dir()

    reopened = FileToolkit(folder)
    listing = reopened.list_files(folders=True)
    assert "report.md" in str(listing.get("warnings"))
    assert "interrupted" in str(listing["warnings"])
    assert "warnings" not in reopened.list_files()
    assert _snapshot(root) == _snapshot(folder) == before
    with pytest.raises(FileExistsError, match="already exists"):
        FileToolkit(root, extra_writable=[folder]).move_file(source.name, str(folder / source.name))
    assert _snapshot(root) == _snapshot(folder) == before


def test_folder_read_reports_a_stopped_doc_move_without_repeating_it(tmp_path: Path) -> None:
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    _check_stopped_move(source, target)
    assert not list(target.glob(".coscribe-move-*"))


def test_folder_read_leaves_in_use_and_nonempty_doc_stages_alone(tmp_path: Path) -> None:
    from coscribe.tools import document_files

    target = tmp_path / "report.md"
    _doc(target, "report")
    stage = tmp_path / (document_files._doc_stage_prefix(target.name) + "abc12345")
    stage.mkdir()
    files = FileToolkit(tmp_path)
    with document_files.reserve_files(tmp_path), ThreadPoolExecutor() as pool:
        assert "warnings" not in pool.submit(files.list_files).result(timeout=5)
        assert stage.is_dir()
    other = stage / "side"
    other.write_bytes(b"unfinished")
    assert "warnings" not in files.list_files()
    assert other.read_bytes() == b"unfinished"
