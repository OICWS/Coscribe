import zipfile
from pathlib import Path
from typing import Any

import pytest
from coscribe_docx.package import Package, W
from docx import Document
from lxml import etree

from coscribe.tools._check_document import build_check_document_tools
from coscribe.tools.office.document_tools import build_document_tools
from coscribe.tools.office.docx import review_findings
from coscribe.tools.office.docx._tracked import revisions, settle

W15 = "{http://schemas.microsoft.com/office/word/2012/wordml}"

CONTRACT = """\
# Service agreement

## Price

The total price is 100 dollars, due within 30 days of the invoice date. {{comment: Final price?}}

## Term

The agreement runs for one year.
"""


def _tools(root: Path) -> dict[str, object]:
    return {tool.__name__: tool for tool in build_document_tools(root)}  # type: ignore[attr-defined]


@pytest.fixture
def redline(tmp_path: Path) -> dict[str, object]:
    tools = _tools(tmp_path)
    tools["WriteDocument"](path="c.docx", content=CONTRACT, comment_author="Ana Lee")
    tools["InsertDocumentText"](path="c.docx", text=" (extended)", context_before="30 days")
    tools["DeleteDocumentText"](path="c.docx", text="100 dollars")
    return tools


def _body(tmp_path: Path) -> str:
    return "\n".join(p.text for p in Document(tmp_path / "c.docx").paragraphs)


def test_read_lists_changes_under_their_heading_and_the_comment_with_its_words(
    tmp_path: Path, redline: dict
) -> None:
    review = redline["ReadDocumentReview"](path="c.docx")

    kinds = {(c["kind"], c["text"], c["under"]) for c in review["changes"]}
    assert kinds == {("insert", " (extended)", "Price"), ("delete", "100 dollars", "Price")}
    assert len({c["id"] for c in review["changes"]}) == 2
    [comment] = review["comments"]
    assert comment["author"] == "Ana Lee"
    assert comment["text"] == "Final price?"
    assert "invoice date" in comment["anchor"]
    assert comment["done"] is False and comment["replies"] == []


def test_one_change_is_accepted_and_the_other_left_for_review(
    tmp_path: Path, redline: dict
) -> None:
    changes = redline["ReadDocumentReview"](path="c.docx")["changes"]
    insert = next(c for c in changes if c["kind"] == "insert")

    result = redline["EditDocumentReview"](
        path="c.docx", operations=[{"op": "accept", "change": insert["id"]}]
    )

    assert result["changes_left"] == 1
    left = redline["ReadDocumentReview"](path="c.docx")["changes"]
    assert [c["kind"] for c in left] == ["delete"]
    redline["EditDocumentReview"](path="c.docx", operations=[{"op": "reject_all"}])
    assert "The total price is 100 dollars, due within 30 days (extended) of" in _body(tmp_path)


def test_a_reply_threads_under_its_comment_and_resolving_closes_the_thread(
    tmp_path: Path, redline: dict
) -> None:
    [comment] = redline["ReadDocumentReview"](path="c.docx")["comments"]

    redline["EditDocumentReview"](
        path="c.docx",
        operations=[
            {"op": "reply", "comment": comment["id"], "text": "Yes, agreed with finance."},
            {"op": "resolve", "comment": comment["id"]},
        ],
        author="Ben Ode",
    )

    [thread] = redline["ReadDocumentReview"](path="c.docx")["comments"]
    assert thread["done"] is True
    [reply] = thread["replies"]
    assert (reply["author"], reply["text"], reply["initials"]) == (
        "Ben Ode",
        "Yes, agreed with finance.",
        "BO",
    )
    assert reply["done"] is True
    with zipfile.ZipFile(tmp_path / "c.docx") as z:
        document = z.read("word/document.xml").decode()
        assert "word/commentsExtended.xml" in z.namelist()
        assert "commentsExtended+xml" in z.read("[Content_Types].xml").decode()
    # Word draws a reply only where the document carries its anchor and reference.
    assert document.count(f'w:commentReference w:id="{reply["id"]}"') == 1
    assert document.count(f'w:commentRangeStart w:id="{reply["id"]}"') == 1

    redline["EditDocumentReview"](
        path="c.docx", operations=[{"op": "reopen", "comment": reply["id"]}]
    )
    assert redline["ReadDocumentReview"](path="c.docx")["comments"][0]["done"] is False


def test_a_new_comment_anchors_to_just_the_words_given(tmp_path: Path, redline: dict) -> None:
    result = redline["EditDocumentReview"](
        path="c.docx", operations=[{"op": "comment", "on": "one year", "text": "Two?"}]
    )

    assert result["open_comments"] == 2
    new = redline["ReadDocumentReview"](path="c.docx")["comments"][-1]
    assert (new["anchor"], new["text"], new["author"]) == ("one year", "Two?", "Coscribe")
    assert "The agreement runs for one year." in _body(tmp_path)


def test_a_failing_operation_saves_nothing(tmp_path: Path, redline: dict) -> None:
    before = (tmp_path / "c.docx").read_bytes()

    with pytest.raises(ValueError, match="operation 2: .*appear 0 times"):
        redline["EditDocumentReview"](
            path="c.docx",
            operations=[
                {"op": "accept_all"},
                {"op": "comment", "on": "no such words", "text": "x"},
            ],
        )
    with pytest.raises(ValueError, match="no tracked change with id 999"):
        redline["EditDocumentReview"](path="c.docx", operations=[{"op": "reject", "change": "999"}])

    assert (tmp_path / "c.docx").read_bytes() == before


def test_threads_written_by_word_are_read_from_comments_extended(
    tmp_path: Path, redline: dict
) -> None:
    [comment] = redline["ReadDocumentReview"](path="c.docx")["comments"]
    redline["EditDocumentReview"](
        path="c.docx", operations=[{"op": "reply", "comment": comment["id"], "text": "Noted."}]
    )
    # As Word leaves it: done on the thread's first comment, under its own part name.
    with zipfile.ZipFile(tmp_path / "c.docx") as z:
        parts = {n: z.read(n) for n in z.namelist()}
    extended = etree.fromstring(parts["word/commentsExtended.xml"])
    first = next(ex for ex in extended if not ex.get(f"{W15}paraIdParent"))
    first.set(f"{W15}done", "1")
    parts["word/commentsExtended.xml"] = etree.tostring(extended)
    with zipfile.ZipFile(tmp_path / "c.docx", "w") as z:
        for name, blob in parts.items():
            z.writestr(name, blob)

    [thread] = redline["ReadDocumentReview"](path="c.docx")["comments"]
    assert thread["done"] is True
    assert [r["text"] for r in thread["replies"]] == ["Noted."]


_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml"


def _change(kind: str, text: str, number: int = 5, author: str = "Ana") -> str:
    tag, t = ("ins", "t") if kind == "insert" else ("del", "delText")
    return (
        f'<w:{tag} w:id="{number}" w:author="{author}" w:date="2026-01-01T00:00:00Z">'
        f"<w:r><w:{t}>{text}</w:{t}></w:r></w:{tag}>"
    )


def _p(content: str = "", properties: str = "") -> str:
    return f"<w:p>{f'<w:pPr>{properties}</w:pPr>' if properties else ''}{content}</w:p>"


def _r(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def _mark(kind: str, number: int = 5, author: str = "Ana") -> str:
    tag = "ins" if kind == "insert" else "del"
    return f'<w:{tag} w:id="{number}" w:author="{author}"/>'


def _row(text: str, mark: str = "", cell: str = "") -> str:
    row = f"<w:trPr>{mark}</w:trPr>" if mark else ""
    return f"<w:tr>{row}<w:tc><w:tcPr>{cell}</w:tcPr>{_p(_r(text))}</w:tc></w:tr>"


def _table(*rows: str) -> str:
    return f'<w:tbl><w:tblPr/><w:tblGrid><w:gridCol w:w="5000"/></w:tblGrid>{"".join(rows)}</w:tbl>'


def _file(path: Path, body: str, **stories: str) -> Path:
    """A document with this body and, by the name of its part, these headers or notes."""
    Document().save(str(path))
    with zipfile.ZipFile(path) as z:
        parts = {name: z.read(name) for name in z.namelist()}
    section, links, types = "", "", ""
    for number, (name, content) in enumerate(stories.items()):
        kind = name.rstrip("0123456789")
        root = {"header": "hdr", "footer": "ftr"}.get(kind, kind)
        if kind in ("header", "footer"):
            section += f'<w:{kind}Reference w:type="default" r:id="s{number}"/>'
        else:
            content = f'<w:{kind[:-1]} w:id="1">{content}</w:{kind[:-1]}>'
        parts[f"word/{name}.xml"] = f"<w:{root} {_NS}>{content}</w:{root}>".encode()
        links += f'<Relationship Id="s{number}" Type="{_LINKS}/{kind}" Target="{name}.xml"/>'
        types += f'<Override PartName="/word/{name}.xml" ContentType="{_TYPE}.{kind}+xml"/>'
    parts["word/document.xml"] = (
        f'<w:document {_NS} xmlns:r="{_LINKS}"><w:body>{body}<w:sectPr>{section}</w:sectPr>'
        "</w:body></w:document>"
    ).encode()
    for name, end, added in (
        ("word/_rels/document.xml.rels", b"</Relationships>", links),
        ("[Content_Types].xml", b"</Types>", types),
    ):
        parts[name] = parts[name].replace(end, added.encode() + end)
    _write(path, parts)
    return path


def _write(path: Path, parts: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w") as z:
        for name, blob in parts.items():
            z.writestr(name, blob)


def _parts(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as z:
        return {name: z.read(name) for name in z.namelist()}


def _shown(path: Path, part: str = "document") -> list[str]:
    """The paragraphs of a part as a reader sees them once every change is settled."""
    root = etree.fromstring(_parts(path)[f"word/{part}.xml"])
    assert not root.xpath(".//w:delText", namespaces={"w": W[1:-1]})
    return ["".join(t.text or "" for t in p.iter(f"{W}t")) for p in root.iter(f"{W}p")]


def _settle_with(tools: dict, how: str, accept: bool, path: str = "r.docx") -> dict:
    """The same decision through each tool that can make it."""
    if how == "tool":
        return tools["AcceptTrackedChanges" if accept else "RejectTrackedChanges"](path=path)
    if how == "author":
        name = "AcceptTrackedChanges" if accept else "RejectTrackedChanges"
        return tools[name](path=path, author="Ana")
    verb = "accept" if accept else "reject"
    if how == "all":
        return tools["EditDocumentReview"](path=path, operations=[{"op": f"{verb}_all"}])
    ids = [c["id"] for c in tools["ReadDocumentReview"](path=path)["changes"]]
    operations = [{"op": verb, "change": i} for i in ids]
    return tools["EditDocumentReview"](path=path, operations=operations)


_HOW = ["tool", "author", "all", "ids"]


@pytest.mark.parametrize("how", _HOW)
@pytest.mark.parametrize("accept", [True, False])
@pytest.mark.parametrize("kind", ["insert", "delete"])
@pytest.mark.parametrize(
    "place", ["document", "header1", "footer1", "footnotes", "endnotes", "first"]
)
def test_a_text_change_is_listed_and_settled_wherever_it_stands(
    tmp_path: Path, place: str, kind: str, accept: bool, how: str
) -> None:
    changed = _p(_r("Keep ") + _change(kind, "this") + _r(" end"))
    stories = {} if place == "document" else {place if place != "first" else "header7": changed}
    path = _file(tmp_path / "r.docx", changed + _p(_r("Last")), **stories)
    part = next(iter(stories), "")
    tools = _tools(tmp_path)

    review = tools["ReadDocumentReview"](path="r.docx")
    ids = [c["id"] for c in review["changes"]]
    assert ids == ["5", *([f"{part}:5"] if part else [])]
    [finding] = review_findings(path)
    assert finding["problem"].startswith(f"{len(ids)} tracked")

    result = _settle_with(tools, how, accept)

    kept = (kind == "insert") == accept
    text = "Keep this end" if kept else "Keep  end"
    assert _shown(path) == [text, "Last"]
    if part:
        assert _shown(path, part) == [text]
    assert result["receipt"]["collateral"] == []
    assert "not_settled" not in result
    assert review_findings(path) == []


@pytest.mark.parametrize("how", _HOW)
@pytest.mark.parametrize("accept", [True, False])
@pytest.mark.parametrize("kind", ["insert", "delete"])
@pytest.mark.parametrize("rows", ["one", "all"])
def test_a_row_goes_or_stays_with_its_change(
    tmp_path: Path, rows: str, kind: str, accept: bool, how: str
) -> None:
    first = _row("North", _mark(kind, 4) if rows == "all" else "")
    table = _table(first, _row("Pier 900", _mark(kind)))
    path = _file(tmp_path / "r.docx", _p(_r("Stock")) + table + _p(_r("Last")))
    tools = _tools(tmp_path)
    listed = tools["ReadDocumentReview"](path="r.docx")["changes"]
    assert listed[-1]["of"] == "table row" and listed[-1]["text"] == "Pier 900"

    result = _settle_with(tools, how, accept)

    kept = (kind == "insert") == accept
    left = ["North", "Pier 900"] if kept else ["North"] if rows == "one" else []
    assert _shown(path) == ["Stock", *left, "Last"]
    assert len(Document(str(path)).tables) == (1 if left else 0)
    assert result["receipt"]["collateral"] == []
    assert review_findings(path) == []


@pytest.mark.parametrize("how", _HOW)
@pytest.mark.parametrize("accept", [True, False])
@pytest.mark.parametrize("kind", ["insert", "delete"])
@pytest.mark.parametrize("held", ["text", "changed text", "nothing"])
def test_a_paragraph_end_joins_or_stays_with_its_change(
    tmp_path: Path, held: str, kind: str, accept: bool, how: str
) -> None:
    content = {"text": _r("One "), "changed text": _change(kind, "One ", 4), "nothing": ""}[held]
    path = _file(
        tmp_path / "r.docx",
        _p(content, f"<w:rPr>{_mark(kind)}</w:rPr>") + _p(_r("two")) + _p(_r("Last")),
    )
    tools = _tools(tmp_path)

    result = _settle_with(tools, how, accept)

    kept = (kind == "insert") == accept
    one = "" if held == "nothing" or (held == "changed text" and not kept) else "One "
    assert _shown(path) == ([one, "two", "Last"] if kept else [f"{one}two", "Last"])
    assert result["receipt"]["collateral"] == []
    assert review_findings(path) == []


def test_deleted_paragraphs_go_one_after_another(tmp_path: Path) -> None:
    gone = f"<w:rPr>{_mark('delete')}</w:rPr>"
    marked = '<w:bookmarkStart w:id="1" w:name="here"/><w:bookmarkEnd w:id="1"/>'
    path = _file(
        tmp_path / "r.docx",
        _p(_r("a"), gone)
        + _p(_r("b"), gone)
        + _p(_r("c"))
        + _p(marked, gone)
        + _p(_r("d"), '<w:jc w:val="center"/>')
        + _p("", gone)
        + _table(_row("cell"))
        + _p(_change("delete", "end"), gone),
    )
    result = _tools(tmp_path)["AcceptTrackedChanges"](path="r.docx")
    # The last paragraph of a document has to stay, as in Word.
    assert _shown(path) == ["abc", "d", "cell", ""]
    assert Document(str(path)).paragraphs[1]._p.xpath("./w:bookmarkStart/@w:name") == ["here"]
    assert "not_settled" not in result


_VMERGE = '<w:vMerge w:val="restart"/>', "<w:vMerge/>"
_GONE = f"<w:rPr>{_mark('delete')}</w:rPr>"
_SPAN = '<w:bookmarkStart w:id="1" w:name="b"/>', '<w:bookmarkEnd w:id="1"/>'
_NOTE = '<w:r><w:commentReference w:id="3"/></w:r>'


@pytest.mark.parametrize(
    ("body", "why"),
    [
        (
            _table(_row("A", _mark("delete"), _VMERGE[0]), _row("", "", _VMERGE[1])),
            "merged with the row below",
        ),
        (_table(_row("A", _mark("delete")).replace("</w:p>", _NOTE + "</w:p>")), "a comment"),
        (
            _table(_row("A", _mark("delete")).replace("</w:p>", _SPAN[0] + "</w:p>"))
            + _p(_SPAN[1]),
            "a bookmark",
        ),
        (
            _table(_row("A", _mark("delete")).replace(_r("A"), _change("insert", "A", 9, "Ben"))),
            "another change",
        ),
        (_p(_r("Head"), '<w:jc w:val="center"/>' + _GONE) + _p(_r("x")), "another format"),
        (_p(_r("A"), _GONE) + _table(_row("B")), "not a paragraph"),
        (_p(_r("A"), _GONE), "no paragraph follows"),
        (
            _p("", _GONE + '<w:sectPr><w:pgSz w:w="9000" w:h="9000"/></w:sectPr>') + _p(_r("x")),
            "a section break",
        ),
        (
            _p("", f"<w:rPr>{_mark('insert', 9, 'Ben')}{_mark('delete')}</w:rPr>") + _p(_r("x")),
            "another change",
        ),
        (_table(_row("A")) + _p("", _GONE) + _table(_row("B")), "two tables apart"),
    ],
)
@pytest.mark.parametrize("part", ["", "header1"])
def test_what_cannot_be_settled_stays_and_is_named(
    tmp_path: Path, body: str, why: str, part: str
) -> None:
    if part and "sectPr" in body:
        pytest.skip("a header has no sections")
    end = "" if why == "no paragraph follows" else _p(_r("Last"))
    content = {part: body + end} if part else {}
    path = _file(tmp_path / "r.docx", (_p(_r("Text")) if part else body) + end, **content)
    before = _parts(path)[f"word/{part or 'document'}.xml"]
    tools = _tools(tmp_path)

    result = tools["AcceptTrackedChanges"](path="r.docx", author="Ana")

    assert result["accepted"] == 0
    [stays] = result["not_settled"]
    assert why in stays and (part or "deleted") in stays
    after = _parts(path)[f"word/{part or 'document'}.xml"]
    assert etree.tostring(etree.fromstring(after)) == etree.tostring(etree.fromstring(before))
    identity = f"{part}:5" if part else "5"
    saved = path.read_bytes()
    with pytest.raises(ValueError, match=f"{identity} can't be accepted here: .*{why}"):
        tools["EditDocumentReview"](
            path="r.docx", operations=[{"op": "accept", "change": identity}]
        )
    assert path.read_bytes() == saved


def test_a_merged_cell_goes_when_all_its_rows_do(tmp_path: Path) -> None:
    table = _table(
        _row("A", _mark("delete", 4), _VMERGE[0]),
        _row("", _mark("delete"), _VMERGE[1]),
        _row("B"),
    )
    path = _file(tmp_path / "r.docx", table + _p(_r("Last")))
    assert _tools(tmp_path)["AcceptTrackedChanges"](path="r.docx")["accepted"] == 2
    assert _shown(path) == ["B", "Last"]


def test_changes_only_word_can_settle_are_counted_by_name_and_author(tmp_path: Path) -> None:
    look = '<w:rPr><w:b/><w:rPrChange w:id="6" w:author="{}"><w:rPr/></w:rPrChange></w:rPr>'
    moved = '<w:moveTo w:id="7" w:author="Ana"><w:r><w:t>moved</w:t></w:r></w:moveTo>'
    body = _p("".join(f"<w:r>{look.format(a)}<w:t>x</w:t></w:r>" for a in ("Ana", "Ben")) + moved)
    path = _file(tmp_path / "r.docx", body + _p(_change("insert", "new")), header1=body)
    tools = _tools(tmp_path)

    review = tools["ReadDocumentReview"](path="r.docx")
    assert review["other_changes"] == 6
    assert "2 formatting in header1" in review["other_kinds"]
    result = tools["AcceptTrackedChanges"](path="r.docx", author="Ana")
    assert result["accepted"] == 1
    named = " ".join(result["not_settled"])
    assert named.count("1 tracked change of formatting") == 2 and "moved text in header1" in named
    [finding] = review_findings(path)
    assert (
        finding["problem"].startswith("6 tracked changes") and "3 in header1" in finding["evidence"]
    )
    everything = tools["EditDocumentReview"](path="r.docx", operations=[{"op": "reject_all"}])
    assert len(everything["not_settled"]) == 4


@pytest.mark.parametrize("accept", [True, False])
@pytest.mark.parametrize("author", ["Ana", "Ben"])
def test_a_deletion_inside_an_insertion_is_settled_apart(
    tmp_path: Path, author: str, accept: bool
) -> None:
    inner = _change("delete", "old ", 6, "Ben")
    outer = _change("insert", "new", 5, "Ana").replace("<w:r>", f"{inner}<w:r>", 1)
    path = _file(tmp_path / "r.docx", _p(_r("A ") + outer) + _p(_r("Last")))
    tools = _tools(tmp_path)

    name = "AcceptTrackedChanges" if accept else "RejectTrackedChanges"
    result = tools[name](path="r.docx", author=author)

    left = tools["ReadDocumentReview"](path="r.docx")["changes"]
    if author == "Ana" and not accept:
        # Taking the insertion away would take the other person's deletion with it.
        assert "another change stands inside it" in result["not_settled"][0]
        assert len(left) == 2
        assert tools[name](path="r.docx")["rejected"] == 2
        assert _shown(path)[0] == "A "
        return
    assert [c["author"] for c in left] == ["Ben" if author == "Ana" else "Ana"]
    assert result["receipt"]["collateral"] == []
    tools["AcceptTrackedChanges"](path="r.docx")
    assert _shown(path)[0] == ("A old new" if (author, accept) == ("Ben", False) else "A new")


def test_a_text_box_is_listed_once_and_settled_in_both_its_drawings(tmp_path: Path) -> None:
    mc = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    wps = 'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"'
    held = _p(_r("Box ") + _change("insert", "new"))
    box = (
        f'<w:r><mc:AlternateContent {mc} {wps}><mc:Choice Requires="wps"><w:drawing>'
        f"<wps:txbx><w:txbxContent>{held}</w:txbxContent></wps:txbx></w:drawing></mc:Choice>"
        f"<mc:Fallback><w:pict><w:txbxContent>{held}</w:txbxContent></w:pict></mc:Fallback>"
        "</mc:AlternateContent></w:r>"
    )
    package = Package(_file(tmp_path / "r.docx", _p(box) + _p(_r("Last"))).read_bytes())
    found = revisions(package)
    assert [r.original for r in found] == [None, found[0].element]
    assert settle(package, found, accept=False) == (1, [])
    assert "".join(package.document.itertext()) == "Box Box Last"


def test_a_note_kept_apart_from_deleted_text_does_not_bring_the_text_back(tmp_path: Path) -> None:
    deleted = _change("delete", "old").replace("</w:r>", '<w:commentReference w:id="3"/></w:r>')
    path = _file(tmp_path / "r.docx", _p(_r("A") + deleted) + _p(_r("Last")))
    _tools(tmp_path)["AcceptTrackedChanges"](path="r.docx")
    assert _shown(path) == ["A", "Last"]
    assert b"commentReference" in _parts(path)["word/document.xml"]


def test_a_bookmark_half_inside_removed_text_keeps_both_ends(tmp_path: Path) -> None:
    half = _change("delete", "old").replace("<w:r>", f"{_SPAN[0]}<w:r>", 1)
    path = _file(tmp_path / "r.docx", _p(half + _r("new") + _SPAN[1]) + _p(_r("Last")))
    result = _tools(tmp_path)["AcceptTrackedChanges"](path="r.docx")
    assert result["receipt"]["collateral"] == []
    saved = _parts(path)["word/document.xml"]
    assert b"bookmarkStart" in saved and b"bookmarkEnd" in saved


def test_two_authors_with_one_id_are_not_settled_together(tmp_path: Path) -> None:
    body = _p(_change("insert", "Legal ", 2, "Ana") + _change("insert", "Dock", 2, "Ben"))
    path = _file(tmp_path / "r.docx", body)
    tools = _tools(tmp_path)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="Ana, Ben share the id 2"):
        tools["EditDocumentReview"](path="r.docx", operations=[{"op": "reject", "change": "2"}])
    assert path.read_bytes() == before
    tools["RejectTrackedChanges"](path="r.docx", author="Ben")
    [left] = tools["ReadDocumentReview"](path="r.docx")["changes"]
    assert left["author"] == "Ana"


def _strict(path: Path) -> None:
    _write(
        path,
        {
            name: blob.replace(
                W[1:-1].encode(), b"http://purl.oclc.org/ooxml/wordprocessingml/main"
            ).replace(_LINKS.encode(), b"http://purl.oclc.org/ooxml/officeDocument/relationships")
            for name, blob in _parts(path).items()
        },
    )


@pytest.mark.parametrize("part", ["", "header1", "footnotes"])
def test_a_strict_file_is_reviewed_and_not_edited(tmp_path: Path, part: str) -> None:
    changed = _p(_change("insert", "Internal estimate"))
    path = _file(
        tmp_path / "r.docx",
        changed if not part else _p(_r("Text")),
        **({part: changed} if part else {}),
    )
    _strict(path)
    tools = _tools(tmp_path)
    [change] = tools["ReadDocumentReview"](path="r.docx")["changes"]
    assert (change["text"], change["author"], change.get("part", "")) == (
        "Internal estimate",
        "Ana",
        part,
    )
    [finding] = review_findings(path)
    assert finding["problem"].startswith("1 tracked")
    before = path.read_bytes()
    for call in (
        lambda: tools["AcceptTrackedChanges"](path="r.docx"),
        lambda: tools["RejectTrackedChanges"](path="r.docx"),
        lambda: tools["EditDocumentReview"](path="r.docx", operations=[{"op": "accept_all"}]),
    ):
        with pytest.raises(ValueError, match="Strict Open XML"):
            call()
    assert path.read_bytes() == before


def test_a_strict_file_without_changes_has_none(tmp_path: Path) -> None:
    path = _file(tmp_path / "r.docx", _p(_r("Text")))
    _strict(path)
    assert review_findings(path) == []


@pytest.mark.parametrize("target", ["comments.xml", "/word/comments.xml"])
def test_classic_comments_keep_their_own_anchors(tmp_path: Path, target: str) -> None:
    path = tmp_path / "comments.docx"
    doc = Document()
    doc.add_comment(doc.add_paragraph().add_run("Amount"), text="Check total.", author="Finance")
    doc.add_comment(doc.add_paragraph().add_run("日期"), text="请核对日期。", author="法务")
    doc.save(path)
    parts = _parts(path)
    assert b"paraId=" not in parts["word/comments.xml"]
    rels = "word/_rels/document.xml.rels"
    assert b'Target="comments.xml"' in parts[rels]
    parts[rels] = parts[rels].replace(b'Target="comments.xml"', f'Target="{target}"'.encode())
    _write(path, parts)
    before = path.read_bytes()

    comments = _tools(tmp_path)["ReadDocumentReview"](path=path.name)["comments"]
    assert [(c["id"], c["author"], c["anchor"], c["text"]) for c in comments] == [
        ("0", "Finance", "Amount", "Check total."),
        ("1", "法务", "日期", "请核对日期。"),
    ]
    assert all(not c["done"] and not c["replies"] for c in comments)
    (check,) = build_check_document_tools(tmp_path, state_dir=tmp_path / ".state")
    report = check(path=path.name)
    assert "review" in report["checked"]
    [finding] = [f for f in report["findings"] if f["where"] == {"part": "comments"}]
    assert finding["problem"] == "2 open comments are still in the document"
    assert "Finance on 'Amount': 'Check total.'" in finding["evidence"]
    assert "法务 on '日期': '请核对日期。'" in finding["evidence"]
    assert path.read_bytes() == before


def test_comments_and_headers_are_found_by_their_links(tmp_path: Path, redline: dict) -> None:
    path = tmp_path / "c.docx"
    parts = _parts(path)
    rels = parts["word/_rels/document.xml.rels"]
    parts["word/_rels/document.xml.rels"] = rels.replace(
        b'Target="comments.xml"', b'Target="/word/notes/said.xml"'
    )
    parts["word/notes/said.xml"] = parts.pop("word/comments.xml")
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
        b"/word/comments.xml", b"/word/notes/said.xml"
    )
    _write(path, parts)
    [comment] = redline["ReadDocumentReview"](path="c.docx")["comments"]
    assert comment["text"] == "Final price?"
    assert any("open comments" in f["problem"] for f in review_findings(path))
    redline["EditDocumentReview"](
        path="c.docx", operations=[{"op": "reply", "comment": comment["id"], "text": "Yes"}]
    )
    [comment] = redline["ReadDocumentReview"](path="c.docx")["comments"]
    assert [r["text"] for r in comment["replies"]] == ["Yes"]
    assert "word/comments.xml" not in _parts(path)


def _threaded(tmp_path: Path, redline: dict, edit: Any) -> dict:
    [comment] = redline["ReadDocumentReview"](path="c.docx")["comments"]
    redline["EditDocumentReview"](
        path="c.docx",
        operations=[
            {"op": "reply", "comment": comment["id"], "text": "One."},
            {"op": "reply", "comment": comment["id"], "text": "Two."},
        ],
    )
    parts = _parts(tmp_path / "c.docx")
    comments = etree.fromstring(parts["word/comments.xml"])
    extended = etree.fromstring(parts["word/commentsExtended.xml"])
    edit(comments, extended)
    parts["word/comments.xml"] = etree.tostring(comments)
    parts["word/commentsExtended.xml"] = etree.tostring(extended)
    _write(tmp_path / "c.docx", parts)
    return redline["ReadDocumentReview"](path="c.docx")


@pytest.mark.parametrize(
    ("value", "done"),
    [("1", True), ("true", True), ("on", True), ("0", False), ("false", False), (None, False)],
)
def test_a_thread_is_done_however_the_file_says_so(
    tmp_path: Path, redline: dict, value: str | None, done: bool
) -> None:
    def edit(comments: Any, extended: Any) -> None:
        extended[0].attrib.pop(f"{W15}done", None)
        if value is not None:
            extended[0].set(f"{W15}done", value)

    [thread] = _threaded(tmp_path, redline, edit)["comments"]
    assert thread["done"] is done


@pytest.mark.parametrize("order", ["replies first", "chain"])
def test_a_thread_holds_together_in_any_order(tmp_path: Path, redline: dict, order: str) -> None:
    def edit(comments: Any, extended: Any) -> None:
        if order == "chain":
            extended[2].set(f"{W15}paraIdParent", extended[1].get(f"{W15}paraId"))
        comments.append(comments[0])
        extended.append(extended[0])

    [thread] = _threaded(tmp_path, redline, edit)["comments"]
    assert thread["text"] == "Final price?" and "invoice date" in thread["anchor"]
    assert sorted(r["text"] for r in thread["replies"]) == ["One.", "Two."]
    redline["EditDocumentReview"](
        path="c.docx", operations=[{"op": "resolve", "comment": thread["replies"][0]["id"]}]
    )
    [thread] = redline["ReadDocumentReview"](path="c.docx")["comments"]
    assert thread["done"] and all(r["done"] for r in thread["replies"])


def test_replies_that_answer_each_other_are_still_listed(tmp_path: Path, redline: dict) -> None:
    def edit(comments: Any, extended: Any) -> None:
        extended[0].set(f"{W15}paraIdParent", extended[1].get(f"{W15}paraId"))

    comments = _threaded(tmp_path, redline, edit)["comments"]
    assert sorted(c["text"] for item in comments for c in (item, *item["replies"])) == [
        "Final price?",
        "One.",
        "Two.",
    ]


@pytest.mark.parametrize("taken", [1, 2, 72, 2**31 - 1])
@pytest.mark.parametrize("tool", ["WriteDocument", "EditDocumentStructure", "ReplaceDocumentText"])
def test_a_new_change_never_takes_an_id_in_use(tmp_path: Path, tool: str, taken: int) -> None:
    look = f'<w:rPr><w:rPrChange w:id="{taken}" w:author="Ana"><w:rPr/></w:rPrChange></w:rPr>'
    legal = _change("insert", "Legal approval needed.", 1 if taken != 1 else 4)
    body = _p(legal) + _p(f"<w:r>{look}<w:t>Old terms</w:t></w:r>") + _p(_r("Dock day"))
    _file(tmp_path / "t.docx", body)
    tools = _tools(tmp_path)
    if tool == "WriteDocument":
        tools[tool](
            path="r.docx",
            content="Use **bay** C.\n\nCall [us](https://example.com).",
            template_path="t.docx",
            track_changes=True,
            change_author="Ops",
        )
    else:
        (tmp_path / "r.docx").write_bytes((tmp_path / "t.docx").read_bytes())
        arguments: dict[str, Any] = {"find": "day", "replace": "night"}
        if tool == "EditDocumentStructure":
            arguments = {"operations": [{"op": "insert", "after": "Dock day", "content": "Bay C"}]}
        tools[tool](path="r.docx", track_changes=True, author="Ops", **arguments)

    root = Document(str(tmp_path / "r.docx")).element
    ids = [
        e.get(f"{W}id") for e in root.iter(f"{W}ins", f"{W}del", f"{W}rPrChange") if e.get(f"{W}id")
    ]
    assert len(ids) == len(set(ids)) and all(int(i) < 2**31 for i in ids)
    new = [
        c["id"]
        for c in tools["ReadDocumentReview"](path="r.docx")["changes"]
        if c["author"] == "Ops" and c["kind"] == "insert"
    ]
    tools["EditDocumentReview"](
        path="r.docx", operations=[{"op": "reject", "change": i} for i in new]
    )
    left = tools["ReadDocumentReview"](path="r.docx")["changes"]
    assert [c["text"] for c in left if c["author"] == "Ana"] == ["Legal approval needed."]


_CONTENT = "Send the [updated policy](https://example.com/new) and **both** now.\n\n[Pay](https://example.com/pay)"


@pytest.mark.parametrize("tool", ["WriteDocument", "EditDocumentStructure"])
@pytest.mark.parametrize("accept", [True, False])
def test_an_inserted_link_goes_with_its_change(tmp_path: Path, tool: str, accept: bool) -> None:
    tools = _tools(tmp_path)
    tools["WriteDocument"](path="t.docx", content="See the [archive](https://example.com/old).")
    if tool == "WriteDocument":
        tools[tool](path="r.docx", content=_CONTENT, track_changes=True, change_author="Ana")
    else:
        operation = {"op": "insert", "after": "See the archive.", "content": _CONTENT}
        tools[tool](
            path="t.docx",
            output_path="r.docx",
            operations=[operation],
            track_changes=True,
            author="Ana",
        )
    old = [] if tool == "WriteDocument" else ["See the archive."]
    _settle_with(tools, "author", accept)
    shown = [text for text in _shown(tmp_path / "r.docx") if text]
    new = ["Send the updated policy and both now.", "Pay"] if accept else []
    assert shown == [*old, *new]
    links = Document(str(tmp_path / "r.docx")).element.xpath(".//w:hyperlink")
    assert len(links) == len(old) + (2 if accept else 0)


@pytest.mark.parametrize("accept", [True, False])
def test_replacing_a_template_marks_all_it_holds(tmp_path: Path, accept: bool) -> None:
    link = f'<w:hyperlink w:anchor="x">{_r("old link")}</w:hyperlink>'
    control = f"<w:sdt><w:sdtContent>{_r('chosen')}</w:sdtContent></w:sdt>"
    field = (
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>DATE</w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    )
    body = _p(link) + _p(_r("a") + "<w:r><w:tab/></w:r>" + control + field)
    body += _p(_change("insert", "pending", 3, "Legal") + _change("delete", "gone", 4, "Legal"))
    _file(tmp_path / "t.docx", body)
    before = etree.fromstring(_parts(tmp_path / "t.docx")["word/document.xml"])
    tools = _tools(tmp_path)
    tools["WriteDocument"](
        path="r.docx",
        content="New policy",
        template_path="t.docx",
        track_changes=True,
        change_author="Ana",
    )
    path = tmp_path / "r.docx"
    assert "old link" in str(tools["ReadDocumentReview"](path="r.docx")["changes"])

    result = _settle_with(tools, "tool" if accept else "author", accept)

    if accept:
        assert "not_settled" not in result
        assert [text for text in _shown(path) if text] == ["New policy"]
        root = etree.fromstring(_parts(path)["word/document.xml"])
        assert not list(root.iter(f"{W}hyperlink", f"{W}tab", f"{W}fldChar"))
        return
    after = etree.fromstring(_parts(path)["word/document.xml"])
    kept = list(after.iter(f"{W}p"))[: len(list(before.iter(f"{W}p")))]
    for old, new in zip(before.iter(f"{W}p"), kept, strict=True):
        for element in (*old.iter(), *new.iter()):
            element.attrib.pop("{http://www.w3.org/XML/1998/namespace}space", None)
        assert etree.tostring(new, method="c14n", exclusive=True) == etree.tostring(
            old, method="c14n", exclusive=True
        )


def test_an_equation_is_not_deleted_as_a_tracked_change(tmp_path: Path) -> None:
    math = "http://schemas.openxmlformats.org/officeDocument/2006/math"
    equation = f'<m:oMath xmlns:m="{math}"><m:r><m:t>x</m:t></m:r></m:oMath>'
    _file(tmp_path / "t.docx", _p(equation))
    with pytest.raises(ValueError, match="equation"):
        _tools(tmp_path)["WriteDocument"](
            path="r.docx", content="New", template_path="t.docx", track_changes=True
        )
    assert not (tmp_path / "r.docx").exists()
