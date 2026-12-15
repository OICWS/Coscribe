"""The Doc's own picture URLs still resolve after moving its staged file and history."""

import json
from pathlib import Path

from coscribe.tools._move_doc import rewrite_doc
from coscribe.tools.office.doc import (
    add_doc_comment,
    read_doc_asset,
    read_doc_comments,
    read_doc_file,
    restore_doc_version,
    save_doc_edits,
)


def test_move_retargets_doc_pictures_and_history_without_rewriting_prose(tmp_path: Path) -> None:
    path = tmp_path / "Sales plan.md"
    side = path.with_suffix(".doc")
    (side / "assets").mkdir(parents=True)
    (side / "assets" / "plot.png").write_bytes(b"plot")
    picture = "![Plot](plan.doc/assets/plot.png)"
    prose = f"plan.doc/assets/plot.png and `{picture}` and ![Other](other.doc/assets/plot.png)"
    source = f"---\r\ncoscribe: doc\r\n---\r\n\r\n{picture}\r\n\r\n{prose}\r\n"
    path.write_bytes(source.encode())
    add_doc_comment(path, block=0, text=picture, author="Reader", sent=False)
    save_doc_edits(
        path,
        read_doc_file(path)["version"],
        [{"op": "replace", "index": 1, "expected": prose, "text": "Updated"}],
    )
    versions = side / "versions"
    receipt = (versions / ".block-save.json").read_bytes()
    rewrite_doc(path, side, "plan.doc", side.name)
    updated = "![Plot](<Sales plan.doc/assets/plot.png>)"
    assert (
        path.read_bytes() == source.replace(picture, updated, 1).replace(prose, "Updated").encode()
    )
    assert read_doc_asset(path, "Sales plan.doc/assets/plot.png") == (b"plot", "image/png")
    [comment] = read_doc_comments(path)
    assert comment["block"] == 0 and comment["text"] == picture
    assert (versions / ".block-save.json").read_bytes() == receipt
    old, current = json.loads((versions / "index.json").read_bytes())
    assert current["version"] == read_doc_file(path)["version"]
    restored = restore_doc_version(path, current["version"], old["version"])
    assert restored["version"] == old["version"]
    assert path.read_bytes() == source.replace(picture, updated, 1).encode()


def test_rename_keeps_comment_on_reference_image_definition(tmp_path: Path) -> None:
    path = tmp_path / "Sales plan.md"
    side = path.with_suffix(".doc")
    (side / "assets").mkdir(parents=True)
    (side / "assets" / "plot.png").write_bytes(b"plot")
    definition = "[plot]: plan.doc/assets/plot.png"
    source = f"---\ncoscribe: doc\n---\n\n![Plot][plot]\n\n{definition}\n"
    path.write_text(source, encoding="utf-8")
    original = add_doc_comment(path, block=1, text="Check the chart", author="Reader", sent=False)

    rewrite_doc(path, side, "plan.doc", side.name)

    updated = "[plot]: <Sales plan.doc/assets/plot.png>"
    assert path.read_text(encoding="utf-8") == source.replace(definition, updated)
    [comment] = read_doc_comments(path)
    assert comment["id"] == original["id"]
    assert comment["block"] == 1 and not comment["detached"]
    assert comment["anchor"]["text"] == updated


def test_anchor_counts_image_blocks_not_identical_lines_in_code(tmp_path: Path) -> None:
    path = tmp_path / "new.md"
    side = path.with_suffix(".doc")
    (side / "assets").mkdir(parents=True)
    image = "![Plot](plan.doc/assets/plot.png)"
    example = f"```markdown\n{image}\n```"
    path.write_text(f"---\ncoscribe: doc\n---\n\n{example}\n\n{image}\n", encoding="utf-8")
    add_doc_comment(path, block=1, text="Real image", author="Reader", sent=False)

    rewrite_doc(path, side, "plan.doc", side.name)

    [comment] = read_doc_comments(path)
    assert example in path.read_text(encoding="utf-8")
    assert comment["block"] == 1 and not comment["detached"]
    assert comment["anchor"] == {"text": "![Plot](new.doc/assets/plot.png)", "nth": 0}
