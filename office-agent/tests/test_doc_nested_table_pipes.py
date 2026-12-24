"""A quoted Doc table survives the intermediate Markdown used for Word export."""

from io import BytesIO

import pytest
from docx import Document

from coscribe.tools.office.doc import docx_markdown
from coscribe.tools.office.docx.toolkit import docx_from_markdown


@pytest.mark.parametrize("prefix", ["", "> "], ids=["top-level", "block-quote"])
def test_doc_table_escaped_pipe_is_not_a_new_column(prefix: str) -> None:
    table = [
        "| Plan | Status |",
        "| --- | --- |",
        r"| A\|B | Signed |",
        r"| `C\|D` | Next |",
        "| Plain | OK |",
    ]
    doc = "---\ncoscribe: doc\n---\n\n" + "\n".join(prefix + row for row in table)
    word = Document(BytesIO(docx_from_markdown(docx_markdown(doc))))
    assert len(word.tables) == 1
    assert [[cell.text for cell in row.cells] for row in word.tables[0].rows] == [
        ["Plan", "Status"],
        ["A|B", "Signed"],
        ["C|D", "Next"],
        ["Plain", "OK"],
    ]
