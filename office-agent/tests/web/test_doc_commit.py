"""Block saves must agree with the Doc and the history the editor can restore."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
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
