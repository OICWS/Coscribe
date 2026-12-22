"""Embedded CSV record separators are data, not row boundaries."""

from pathlib import Path

import pytest

from coscribe.tools._workspace import WorkspaceScope
from coscribe.tools.office.xlsx.csv_blocks import expand_blocks


@pytest.mark.parametrize("encoding", ["utf-8-sig", "gb18030"])
@pytest.mark.parametrize("inside", ["\n", "\r\n", "\r", "\n\n"])
def test_csv_keeps_embedded_breaks_without_moving_rows(
    tmp_path: Path, encoding: str, inside: str
) -> None:
    note = f'First, "urgent"{inside}第二行'
    quoted = note.replace('"', '""')
    text = f'ID,Note\r\n001,"{quoted}"\r\n\r\n002,"=line{inside}two"\r\n003,42\r\n'
    path = tmp_path / "input.csv"
    source = text.encode(encoding)
    path.write_bytes(source)

    (block,) = expand_blocks(WorkspaceScope(tmp_path), [{"sheet": "Log", "from_csv": path.name}])

    assert block["rows"] == [
        ["ID", "Note"],
        ["001", note],
        [],
        ["002", {"v": f"=line{inside}two", "text": True}],
        ["003", 42],
    ]
    assert path.read_bytes() == source


def test_unicode_line_separator_inside_a_field_does_not_create_a_csv_row(tmp_path: Path) -> None:
    path = tmp_path / "input.csv"
    path.write_bytes("id,note\n1,first\u2028second\n2,third\n".encode())
    (block,) = expand_blocks(WorkspaceScope(tmp_path), [{"sheet": "Log", "from_csv": path.name}])
    assert block["rows"] == [["id", "note"], [1, "first\u2028second"], [2, "third"]]
