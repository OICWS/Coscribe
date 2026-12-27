"""A sidecar that cannot safely be read is not an empty sidecar."""

import json
from pathlib import Path

import pytest

from coscribe.tools.office.doc import add_doc_comment, read_doc_comments, remember_doc_version
from coscribe.tools.office.doc.history import plan_versions

DOC = "---\ncoscribe: doc\n---\n\n# Logistics\n\n"


@pytest.mark.parametrize(
    "damaged", [b"[", b"{}", b"[]", b'[{"version":"wrong","source":"seen"}]', None]
)
def test_untrusted_history_cannot_discard_snapshots(tmp_path: Path, damaged: bytes | None) -> None:
    path = tmp_path / "dock.md"
    for n in (8, 19, 32):
        path.write_text(DOC + str(n))
        remember_doc_version(path, "seen")
    folder = path.with_suffix(".doc") / "versions"
    index = folder / "index.json"
    if damaged is None:
        index.unlink()
    else:
        index.write_bytes(damaged)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    body = path.read_bytes()
    with pytest.raises(ValueError):
        remember_doc_version(path, "seen")
    with pytest.raises(ValueError):
        plan_versions(folder, body, body + b" updated")
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
    assert path.read_bytes() == body


def test_empty_history_without_existing_snapshots_can_start(tmp_path: Path) -> None:
    p = tmp_path / "dock.md"
    p.write_text(DOC + "32")
    folder = p.with_suffix(".doc") / "versions"
    folder.mkdir(parents=True)
    (folder / "index.json").write_text("[]")
    v = remember_doc_version(p, "seen")
    assert (folder / f"{v}.md").read_bytes() == p.read_bytes()


def test_comment_bom_does_not_hide_previous_discussion(tmp_path: Path) -> None:
    p = tmp_path / "dock.md"
    p.write_text(DOC + "32")
    add_doc_comment(p, block=0, text="Before", author="A", sent=False)
    store = p.with_suffix(".doc") / "comments.json"
    store.write_bytes(b"\xef\xbb\xbf" + store.read_bytes())
    add_doc_comment(p, block=0, text="After", author="B", sent=False)
    assert [c["text"] for c in read_doc_comments(p)] == ["Before", "After"]


@pytest.mark.parametrize("bad", [None, {"comments": {}}, {"comments": [{"id": "keep"}, {}]}])
def test_unrecognized_comment_data_not_overwritten(tmp_path: Path, bad: object) -> None:
    p = tmp_path / "dock.md"
    p.write_text(DOC + "32")
    store = p.with_suffix(".doc") / "comments.json"
    store.parent.mkdir()
    before = json.dumps(bad).encode()
    store.write_bytes(before)
    with pytest.raises(ValueError):
        add_doc_comment(p, block=0, text="After", author="B", sent=False)
    assert store.read_bytes() == before


def test_unreadable_existing_discussion_is_not_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    p = tmp_path / "dock.md"
    p.write_text(DOC + "32")
    add_doc_comment(p, block=0, text="Before", author="A", sent=False)
    store = p.with_suffix(".doc") / "comments.json"
    before = store.read_bytes()
    original = Path.read_text

    def unavailable(path: Path, *args, **kwargs):
        if path == store:
            raise PermissionError("temporarily unavailable")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", unavailable)
    with pytest.raises(PermissionError):
        add_doc_comment(p, block=0, text="After", author="B", sent=False)
    assert store.read_bytes() == before


@pytest.mark.parametrize(
    ("first_save", "unexpected"), [(True, ""), (False, ""), (True, "extra"), (True, "changed")]
)
@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_interrupted_before_body_can_reopen_and_save_again(
    tmp_path: Path, first_save: bool, unexpected: str, newline: str
) -> None:
    """State produced when companions and intent are durable but the body is still the original."""
    import hashlib

    from coscribe.tools.office.doc.files import version_of

    p = tmp_path / "dock.md"
    a, b = ((DOC + n).replace("\n", newline).encode("utf-8") for n in ("32", "41"))
    p.write_bytes(a)
    folder = p.with_suffix(".doc") / "versions"
    folder.mkdir(parents=True)
    index = folder / "index.json"
    if not first_save:
        remember_doc_version(p, "seen")
    prev = None if first_save else index.read_text()
    outputs, _ = plan_versions(folder, a, b)
    for dest, val in outputs.items():
        dest.write_bytes(val)
    (folder / ".block-save.json").write_text(
        json.dumps(
            {
                "previous_index": prev,
                "base": {"source": hashlib.sha256(a).hexdigest()},
                "history": {
                    dest.name: hashlib.sha256(val).hexdigest() for dest, val in outputs.items()
                },
            }
        )
    )
    if unexpected:
        other = folder / ("foreign.md" if unexpected == "extra" else f"{version_of(b)}.md")
        other.write_bytes(b"not from the staged operation")
        with pytest.raises(ValueError):
            remember_doc_version(p, "seen")
        assert other.read_bytes() == b"not from the staged operation"
        assert p.read_bytes() == a
        return
    assert remember_doc_version(p, "seen") == version_of(a)
    assert p.read_bytes() == a
    assert (folder / f"{version_of(b)}.md").read_bytes() == b
    # A subsequent ordinary edit need not erase an unindexed companion to proceed.
    _, retired = plan_versions(folder, a, b"another")
    assert version_of(b) not in retired


def test_normal_retirement_does_not_prune_unindexed_bytes(tmp_path: Path) -> None:
    path = tmp_path / "dock.md"
    path.write_text(DOC + "base")
    remember_doc_version(path, "seen")
    folder = path.with_suffix(".doc") / "versions"
    orphan = folder / "unlisted.md"
    orphan.write_bytes(b"Do not guess its owner")
    path.write_text(DOC + "first")
    previous = remember_doc_version(path, "you")
    path.write_text(DOC + "latest")
    remember_doc_version(path, "you")
    assert not (folder / f"{previous}.md").exists()
    assert orphan.read_bytes() == b"Do not guess its owner"
