"""Block saves must agree with the Doc and the history the editor can restore."""

import json
import multiprocessing
import os
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from itertools import groupby
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from .helpers import FakeToolCallingChatModel, _client_lg

_URL = "/api/threads/{}/doc/blocks"
_DOC = b"---\r\ncoscribe: doc\r\n---\r\n\r\nFirst.\r\n\r\n![Plot](plan.doc/assets/plot.png)\r\n"


def _workspace(tmp_path: Path) -> Path:
    path = tmp_path / "workspace" / "plan.md"
    assets = path.with_suffix(".doc") / "assets"
    assets.mkdir(parents=True)
    Image.new("RGB", (4, 3), "navy").save(assets / "plot.png")
    path.write_bytes(_DOC)
    return path


def _draft(version: str, text: str) -> dict[str, Any]:
    return {
        "path": "plan.md",
        "version": version,
        "edits": [{"op": "replace", "index": 0, "expected": "First.", "text": text}],
    }


@pytest.mark.parametrize("failure", ["index", "body"])
def test_failed_publication_leaves_the_same_draft_safe_to_retry_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    path = _workspace(tmp_path)
    index = path.with_suffix(".doc") / "versions" / "index.json"
    url = _URL.format("t_one")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        version = client.get(url, params={"path": path.name}).json()["version"]
        draft = _draft(version, "Second.")
        before = index.read_bytes()
        write_text, replace = Path.write_text, os.replace

        # Fail only the editor's new entry, whether written directly or renamed into place.
        def check(data: str) -> None:
            if failure == "index" and json.loads(data)[-1]["source"] == "you":
                raise OSError("history disk full")

        def write(file: Path, data: str, **kwargs: Any) -> int:
            if file == index:
                check(data)
            return write_text(file, data, **kwargs)

        def publish(src: Path, dst: Path) -> None:
            if failure == "body" and Path(dst) == path:
                raise PermissionError("open in another program")
            if Path(dst) == index:
                check(Path(src).read_text(encoding="utf-8"))
            replace(src, dst)

        with monkeypatch.context() as fault:
            fault.setattr(Path, "write_text", write)
            fault.setattr(os, "replace", publish)
            failed = client.put(url, json=draft)
        after = path.read_bytes(), index.read_bytes()
        snapshots = {p.stem for p in index.parent.glob("*.md")}
        retried = client.put(url, json=draft)

    assert (failed.status_code, retried.status_code) == (422, 200)
    assert after == (_DOC, before)
    assert snapshots == {version}
    saved = retried.json()["version"]
    assert [entry["version"] for entry in json.loads(index.read_bytes())] == [version, saved]
    assert (
        (index.parent / f"{saved}.md").read_bytes()
        == path.read_bytes()
        == _DOC.replace(b"First.", b"Second.")
    )


def test_conflicting_draft_is_refused_without_changing_other_bytes_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _workspace(tmp_path)
    image = path.with_suffix(".doc") / "assets" / "plot.png"
    pixels = image.read_bytes()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        version = client.get(_URL.format("t_one"), params={"path": path.name}).json()["version"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            writes = {
                text: pool.submit(client.put, _URL.format(thread), json=_draft(version, text))
                for thread, text in [("t_one", "A."), ("t_two", "B.")]
            }
            responses = {
                write.result().status_code: (text, write.result()) for text, write in writes.items()
            }

    assert responses.keys() == {200, 409}
    winner, saved = responses[200]
    # The editor retains the losing draft on 409 with changed=true.
    _, conflict = responses[409]
    assert conflict.json()["changed"] is True
    assert path.read_bytes() == _DOC.replace(b"First.", winner.encode())
    assert image.read_bytes() == pixels
    versions = path.with_suffix(".doc") / "versions"
    assert {p.stem: p.read_bytes() for p in versions.glob("*.md")} == {
        version: _DOC,
        saved.json()["version"]: path.read_bytes(),
    }


def test_picture_upload_during_confirmation_does_not_fail_a_saved_edit_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from threading import Event

    from coscribe.tools._file_locks import file_lock
    from coscribe.tools.office.doc import assets

    path = _workspace(tmp_path)
    pictures = path.with_suffix(".doc") / "assets"
    pixels = (pictures / "plot.png").read_bytes()
    replaced, uploading = Event(), Event()
    replace = os.replace

    def publish(source: Path, target: Path) -> None:
        replace(source, target)
        if target == path:
            replaced.set()
            # Resume as soon as the uploader reaches the lock or finishes without one.
            assert uploading.wait(5)

    def upload_lock(doc: Path) -> Any:
        uploading.set()
        return file_lock(doc)

    def upload() -> None:
        assert replaced.wait(5)
        assets.add_doc_asset(path, "second.png", pixels)
        uploading.set()

    url = _URL.format("t_one")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        version = client.get(url, params={"path": path.name}).json()["version"]
        monkeypatch.setattr(os, "replace", publish)
        monkeypatch.setattr(assets, "file_lock", upload_lock, raising=False)
        with ThreadPoolExecutor(max_workers=1) as pool:
            picture = pool.submit(upload)
            saved = client.put(url, json=_draft(version, "Second."))
            picture.result()

    assert path.read_bytes() == _DOC.replace(b"First.", b"Second.")
    assert (pictures / "second.png").read_bytes() == pixels
    assert saved.status_code == 200


def test_external_doc_text_is_refused_before_staging_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import patch

    from coscribe.tools.office.doc import files

    path = _workspace(tmp_path)
    url = _URL.format("t_one")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        version = client.get(url, params={"path": path.name}).json()["version"]
        external = _DOC + b"\r\nOutside addition.\r\n"
        path.write_bytes(external)
        with patch.object(
            files._BlockSave, "prepare", autospec=True, side_effect=files._BlockSave.prepare
        ) as prepare:
            response = client.put(url, json=_draft(version, "Updated."))
        prepare.assert_not_called()
        assert response.status_code == 409
        assert "Review the latest version" in response.json()["error"]
        assert path.read_bytes() == external
        latest = client.get(url, params={"path": path.name}).json()
        assert client.put(url, json=_draft(latest["version"], "Updated.")).status_code == 200
        assert b"Updated." in path.read_bytes() and b"Outside addition." in path.read_bytes()


def _interrupt_picture_save(path: Path, pixels: bytes, after: bool) -> None:
    from unittest.mock import patch

    from coscribe.tools import add_doc_asset, read_doc_file, save_doc_edits

    current = read_doc_file(path)
    src = add_doc_asset(path, "plot.png", pixels)["src"]
    assert src != "plan.doc/assets/plot.png"
    edits = _draft(current["version"], "Second.")["edits"]
    edits.append(
        {
            "op": "replace",
            "index": 1,
            "expected": current["blocks"][1]["text"],
            "text": f"![Plot]({src})",
        }
    )
    replace = os.replace

    def publish(source: Path, target: Path) -> None:
        if Path(target) == path and not after:
            os._exit(73)
        replace(source, target)
        if Path(target) == path:
            os._exit(73)

    with patch.object(os, "replace", publish):
        save_doc_edits(path, current["version"], edits)


@pytest.mark.parametrize("after", [False, True], ids=["before-body", "after-body"])
def test_interrupted_doc_opens_with_matching_body_and_picture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, after: bool
) -> None:
    path = _workspace(tmp_path)
    old = (path.with_suffix(".doc") / "assets" / "plot.png").read_bytes()
    replacement = BytesIO()
    Image.new("RGB", (4, 3), "gold").save(replacement, "PNG")
    new = replacement.getvalue()
    writer = multiprocessing.get_context("spawn").Process(
        target=_interrupt_picture_save, args=(path, new, after)
    )
    writer.start()
    writer.join(90)
    if writer.is_alive():
        writer.kill()
        writer.join()
    assert writer.exitcode == 73

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        url = _URL.format("t_one")
        opened = client.get(url, params={"path": path.name})
        assert opened.status_code == 200
        paragraph, picture = opened.json()["blocks"]
        assert paragraph["text"] == ("Second." if after else "First.")
        src = picture["text"].removeprefix("![Plot](").removesuffix(")")
        image = client.get(url.replace("blocks", "asset"), params={"path": path.name, "src": src})
        assert image.status_code == 200
        assert image.content == (new if after else old)
        with Image.open(BytesIO(image.content)) as decoded:
            decoded.load()


@pytest.mark.parametrize("failure", ["full", "rollback"])
def test_failed_group_reopens_previous_doc_and_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    import errno

    from coscribe.tools import add_doc_asset

    path = _workspace(tmp_path)
    folder = path.with_suffix(".doc")
    index = folder / "versions/index.json"
    original = (folder / "assets/plot.png").read_bytes()
    gold = BytesIO()
    Image.new("RGB", (4, 3), "gold").save(gold, "PNG")
    src = add_doc_asset(path, "plot.png", gold.getvalue())["src"]
    url = _URL.format("t_one")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        previous = client.get(url, params={"path": path.name}).json()
        draft = _draft(previous["version"], "Second.")
        draft["edits"].append(
            {
                "op": "replace",
                "index": 1,
                "expected": previous["blocks"][1]["text"],
                "text": f"![Plot]({src})",
            }
        )
        old_index = index.read_bytes()
        write, replace = Path.write_bytes, os.replace
        faults = []

        def stage(file: Path, data: bytes) -> int:
            if failure == "full" and file.parent == path.parent and b"Second." in data:
                faults.append("full")
                raise OSError(errno.ENOSPC, "disk full")
            return write(file, data)

        def publish(source: Path, destination: Path) -> None:
            if failure == "rollback":
                if Path(destination) == path:
                    faults.append("body")
                    raise PermissionError("body locked")
                if Path(destination) == index and Path(source).read_bytes() == old_index:
                    faults.append("rollback")
                    raise PermissionError("index locked")
            replace(source, destination)

        with monkeypatch.context() as fault:
            fault.setattr(Path, "write_bytes", stage)
            fault.setattr(os, "replace", publish)
            failed = client.put(url, json=draft)
        # replace_with_retry repeats each locked replace on Windows. Check that
        # both stages failed in order independently of the OS retry count.
        stages = [stage for stage, _ in groupby(faults)]
        assert stages == (["full"] if failure == "full" else ["body", "rollback"])
        assert failed.status_code == 422
        assert path.read_bytes() == _DOC
        reopened = client.get(url, params={"path": path.name})
        assert reopened.json() == previous
        assert index.read_bytes() == old_index
        assert (index.parent / f"{previous['version']}.md").read_bytes() == _DOC
        assert (folder / "assets/plot.png").read_bytes() == original
        assert "retry" in failed.json()["error"].lower()
        assert client.put(url, json=draft).status_code == 200
        assert src in path.read_text(encoding="utf-8")
        assert (path.parent / src).read_bytes() == gold.getvalue()
