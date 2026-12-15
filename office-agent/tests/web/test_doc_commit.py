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
