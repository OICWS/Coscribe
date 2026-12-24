"""EditPdf moves, inserts and removes pages with what belongs to them: labels, the opening page,
layers, tags and alternative text. What can't go along stops the change, the file untouched."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pytest
from coscribe_pdf import PDFIUM_LOCK
from pypdf import PdfReader, PdfWriter
from pypdf.constants import PageLabelStyle
from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    DictionaryObject,
    NameObject,
    NullObject,
    NumberObject,
    TextStringObject,
)
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools.office.document_tools import build_document_tools


def _edit(root: Path, *ops: dict[str, Any], source: str = "book.pdf") -> dict[str, Any]:
    edit = next(t for t in build_document_tools(root) if t.__name__ == "EditPdf")
    return edit(path=source, ops=list(ops), save_as="out.pdf")


def _refusal(root: Path, *ops: dict[str, Any]) -> str:
    """Why the change was refused, after checking that it left every file as it was."""
    before = {path.name: path.read_bytes() for path in root.glob("*.pdf")}
    with pytest.raises(ValueError) as refused:
        _edit(root, *ops)
    assert {path.name: path.read_bytes() for path in root.glob("*.pdf")} == before
    return str(refused.value)


def _book(path: Path, titles: list[str]) -> PdfWriter:
    sheet = Canvas(str(path))
    for title in titles:
        sheet.drawString(72, 500, title)
        sheet.showPage()
    sheet.save()
    return PdfWriter(clone_from=path)


def _out(root: Path) -> PdfReader:
    return PdfReader(root / "out.pdf")


def _titles(pdf: PdfReader) -> list[str]:
    return [page.extract_text().strip() for page in pdf.pages]


def _dict(**entries: Any) -> DictionaryObject:
    return DictionaryObject({NameObject(f"/{key}"): value for key, value in entries.items()})


# --- which pages -----------------------------------------------------------------------------


@pytest.mark.parametrize("pages", ["2-", "-2", "1,3-"])
@pytest.mark.parametrize("op", [{"op": "delete"}, {"op": "keep"}, {"op": "move", "to": 1}])
def test_a_range_without_both_ends_is_refused(tmp_path: Path, op: dict[str, Any], pages: str):
    _book(tmp_path / "book.pdf", ["One", "Two", "Three", "Four"])

    assert "write numbers and ranges" in _refusal(tmp_path, {**op, "pages": pages})


def test_a_page_moved_twice_is_refused_not_duplicated(tmp_path: Path):
    _book(tmp_path / "book.pdf", ["One", "Two", "Three"])

    assert "list each page only once" in _refusal(
        tmp_path, {"op": "move", "pages": "2-3,3", "to": 1}
    )

    _edit(tmp_path, {"op": "move", "pages": "3,2", "to": 1})
    assert _titles(_out(tmp_path)) == ["Three", "Two", "One"]


# --- page labels -----------------------------------------------------------------------------


def _labelled(root: Path) -> None:
    writer = _book(root / "book.pdf", ["Cover", "Terms", "Fees", "Map"])
    writer.set_page_label(0, 0, prefix="Cover")
    writer.set_page_label(1, 2, style=PageLabelStyle.DECIMAL, start=7)
    writer.set_page_label(3, 3, prefix="Map-A")
    writer.write(root / "book.pdf")


@pytest.mark.parametrize("renumber", [True, False])
def test_a_moved_page_keeps_its_label(tmp_path: Path, renumber: bool):
    _labelled(tmp_path)

    _edit(tmp_path, {"op": "move", "pages": "3-4", "to": 1, "renumber": renumber})

    assert _titles(_out(tmp_path)) == ["Fees", "Map", "Cover", "Terms"]
    assert _out(tmp_path).page_labels == ["8", "Map-A", "Cover", "7"]


def test_an_inserted_page_brings_its_label_and_shifts_no_other(tmp_path: Path):
    _labelled(tmp_path)
    appendix = _book(tmp_path / "appendix.pdf", ["Front", "Sites"])
    appendix.set_page_label(0, 1, style=PageLabelStyle.UPPERCASE_ROMAN, prefix="App-", start=3)
    appendix.write(tmp_path / "appendix.pdf")
    _book(tmp_path / "plain.pdf", ["Note"])

    _edit(
        tmp_path,
        {"op": "insert", "from": "appendix.pdf", "pages": "2", "at": 3},
        {"op": "insert", "from": "plain.pdf", "at": 6},
    )

    assert _titles(_out(tmp_path)) == ["Cover", "Terms", "Sites", "Fees", "Map", "Note"]
    assert _out(tmp_path).page_labels == ["Cover", "7", "App-IV", "8", "Map-A", "6"]


def test_labels_that_only_count_the_pages_go_on_counting(tmp_path: Path):
    writer = _book(tmp_path / "book.pdf", ["One", "Two", "Three"])
    writer.set_page_label(0, 2, style=PageLabelStyle.DECIMAL)
    writer.write(tmp_path / "book.pdf")
    _book(tmp_path / "plain.pdf", ["Note"])

    _edit(
        tmp_path,
        {"op": "insert", "from": "plain.pdf", "at": 2},
        {"op": "move", "pages": "4", "to": 1},
    )

    assert _titles(_out(tmp_path)) == ["Three", "One", "Note", "Two"]
    assert _out(tmp_path).page_labels == ["1", "2", "3", "4"]


# --- the page the file opens at --------------------------------------------------------------


def _opening(root: Path, form: str, page: int = 1) -> None:
    writer = _book(root / "book.pdf", ["Cover", "Map", "Notes"])
    place: Any = writer.pages[page].indirect_reference
    if form == "number":
        place = NumberObject(page)
    dest: Any = ArrayObject([place, NameObject("/XYZ"), *map(NumberObject, (0, 400, 2))])
    if form == "name":
        writer.add_named_destination("start", page)
        dest = TextStringObject("start")
    if form in ("action", "chain"):
        dest = _dict(S=NameObject("/GoTo"), D=dest)
    if form == "chain":
        dest[NameObject("/Next")] = _dict(S=NameObject("/Named"), N=NameObject("/Print"))
    writer.root_object[NameObject("/OpenAction")] = dest
    writer.write(root / "book.pdf")


def _opens_at(pdf: PdfReader) -> str:
    opening = pdf.root_object["/OpenAction"]
    dest = opening["/D"] if isinstance(opening, DictionaryObject) else opening
    page = (
        pdf.named_destinations[dest].raw_get("/Page")
        if isinstance(dest, str)
        else list.__getitem__(dest, 0)
    )
    return next(p.extract_text().strip() for p in pdf.pages if p.indirect_reference == page)


@pytest.mark.parametrize("form", ["page", "number", "name", "action", "chain"])
@pytest.mark.parametrize(
    "op",
    [
        {"op": "move", "pages": "2", "to": 3},
        {"op": "delete", "pages": "1"},
        {"op": "keep", "pages": "2-3"},
        {"op": "insert", "from": "plain.pdf", "at": 1},
    ],
)
def test_the_file_still_opens_at_the_same_page(tmp_path: Path, form: str, op: dict[str, Any]):
    _opening(tmp_path, form)
    _book(tmp_path / "plain.pdf", ["Note"])

    _edit(tmp_path, op)

    assert _opens_at(_out(tmp_path)) == "Map"


@pytest.mark.parametrize("form", ["page", "number", "name", "action"])
@pytest.mark.parametrize("op", [{"op": "delete", "pages": "2"}, {"op": "keep", "pages": "1,3"}])
def test_a_file_whose_opening_page_goes_opens_at_its_start(
    tmp_path: Path, form: str, op: dict[str, Any]
):
    _opening(tmp_path, form)

    receipt = _edit(tmp_path, op)["receipt"]

    assert "/OpenAction" not in _out(tmp_path).root_object
    assert "opening page, which was removed" in receipt["allowed_consequences"]


def test_an_opening_that_runs_more_than_the_removed_page_is_refused(tmp_path: Path):
    _opening(tmp_path, "chain")

    assert "opening this file goes to a page being removed" in _refusal(
        tmp_path, {"op": "delete", "pages": "2"}
    )


# --- layers ----------------------------------------------------------------------------------


def _layers(root: Path, base: str, states: str) -> None:
    """A page with a layer for each of `states`, "1" shown and "0" hidden, drawn as a black
    square from left to right, one of them inside a form. Their names are also words of the PDF
    format."""
    names = ("A", "P", "Annots")
    writer = _book(root / "layers.pdf", ["Site plan"])
    page = writer.pages[0]
    groups = [
        writer._add_object(_dict(Type=NameObject("/OCG"), Name=TextStringObject(f"Layer {i}")))
        for i in range(len(states))
    ]
    form = page.get_contents().clone(writer, force_duplicate=True)
    form.set_data(f"/OC /{names[0]} BDC 100 200 50 50 re f EMC".encode())
    form.update(
        _dict(
            Type=NameObject("/XObject"),
            Subtype=NameObject("/Form"),
            BBox=ArrayObject(map(NumberObject, (0, 0, 595, 842))),
            Resources=_dict(Properties=_dict(**{names[0]: groups[0]})),
        )
    )
    content = page.get_contents()
    squares = "".join(
        f"/OC /{names[i]} BDC {100 * i + 100} 200 50 50 re f EMC\n" for i in range(1, len(states))
    )
    content.set_data(content.get_data() + b"\n/Shape Do\n" + squares.encode())
    page[NameObject("/Contents")] = writer._add_object(content)
    resources = page["/Resources"]
    resources[NameObject("/Properties")] = _dict(
        **{names[i]: group for i, group in enumerate(groups) if i}
    )
    resources[NameObject("/XObject")] = _dict(Shape=writer._add_object(form))
    listed = [g for g, state in zip(groups, states, strict=True) if state == "01"[base == "OFF"]]
    key = "ON" if base == "OFF" else "OFF"
    default = _dict(BaseState=NameObject(f"/{base}"), Order=ArrayObject([ArrayObject(groups)]))
    default[NameObject(f"/{key}")] = ArrayObject(listed)
    default[NameObject("/Locked")] = ArrayObject(groups[:1])
    writer.root_object[NameObject("/OCProperties")] = _dict(OCGs=ArrayObject(groups), D=default)
    writer.write(root / "layers.pdf")


def _squares(path: Path, page: int, count: int) -> str:
    with PDFIUM_LOCK, pdfium.PdfDocument(path) as document:
        image = document[page].render().to_pil().convert("L")
    return "".join(
        "1" if image.getpixel((125 + 100 * i, image.height - 225)) < 128 else "0"
        for i in range(count)
    )


@pytest.mark.parametrize("base", ["ON", "OFF"])
@pytest.mark.parametrize("target", ["book.pdf", "own-layers.pdf"])
def test_an_inserted_page_shows_and_hides_the_same_layers(tmp_path: Path, base: str, target: str):
    _layers(tmp_path, "OFF" if base == "ON" else "ON", "01")
    (tmp_path / "layers.pdf").rename(tmp_path / "own-layers.pdf")
    _layers(tmp_path, base, "010")
    _book(tmp_path / "book.pdf", ["Report"])
    assert _squares(tmp_path / "layers.pdf", 0, 3) == "010"

    report = _edit(tmp_path, {"op": "insert", "from": "layers.pdf", "at": 1}, source=target)

    assert _squares(tmp_path / "out.pdf", 0, 3) == "010"
    if target == "own-layers.pdf":
        assert _squares(tmp_path / "out.pdf", 1, 2) == "01"
    assert "layers of the inserted pages" in report["receipt"]["allowed_consequences"]
    layers = _out(tmp_path).root_object["/OCProperties"]
    assert len(layers["/OCGs"]) == (5 if target == "own-layers.pdf" else 3)
    assert layers["/D"]["/Order"][-1]["/Name"] == "Layer 2"


def test_layers_read_by_another_intent_are_refused(tmp_path: Path):
    _layers(tmp_path, "ON", "01")
    writer = PdfWriter(clone_from=tmp_path / "layers.pdf")
    writer.root_object["/OCProperties"]["/D"][NameObject("/Intent")] = NameObject("/Design")
    writer.write(tmp_path / "layers.pdf")
    _book(tmp_path / "book.pdf", ["Report"])

    assert "layers whose visibility" in _refusal(tmp_path, {"op": "insert", "from": "layers.pdf"})


# --- tags ------------------------------------------------------------------------------------


def _tagged(path: Path, name: str, pages: int = 2, extra: str = "") -> None:
    """Pages of a heading, a picture with alternative text, a table cell that names its header by
    an ID, and a tagged link, as browsers and office programs export them."""
    sheet = Canvas(str(path))
    for n in range(1, pages + 1):
        for mark, (tag, text) in enumerate(
            [("H1", f"{name} {n}"), ("Figure", ""), ("TH", "Site"), ("TD", "Oslo")]
        ):
            sheet.addLiteral(f"/{tag} <</MCID {mark}>> BDC")
            if text:
                sheet.drawString(72, 700 - 40 * mark, text)
            else:
                sheet.rect(72, 640, 100, 30, fill=1)
            sheet.addLiteral("EMC")
        sheet.linkURL("https://example.org/", (72, 400, 150, 425))
        sheet.showPage()
    sheet.save()
    writer = PdfWriter(clone_from=path)
    tree = _dict(Type=NameObject("/StructTreeRoot"))
    root = writer._add_object(tree)
    document = _dict(S=NameObject("/Document"), P=root, K=ArrayObject())
    body = writer._add_object(document)
    tree[NameObject("/K")] = body
    tree[NameObject("/RoleMap")] = _dict(Title=NameObject("/H1" if name == "Book" else "/H2"))
    nums, names = ArrayObject(), ArrayObject()

    def element(parent: Any, role: str, kid: Any = None, **entries: Any) -> Any:
        made = _dict(S=NameObject(f"/{role}"), P=parent, K=ArrayObject(), **entries)
        ref = writer._add_object(made)
        parent.get_object()["/K"].append(ref)
        if kid is not None:
            made["/K"].append(kid)
        return ref

    for n, page in enumerate(writer.pages, 1):
        on = {"Pg": page.indirect_reference}
        head = element(body, "Title", NumberObject(0), **on)
        figure = element(
            body, "Figure", NumberObject(1), Alt=TextStringObject(f"{name} plan {n}"), **on
        )
        if extra:
            figure.get_object()[NameObject(extra)] = TextStringObject("x")
        row = element(element(body, "Table"), "TR")
        cell_id = TextStringObject(f"cell{n}")
        header = element(row, "TH", NumberObject(2), ID=cell_id, **on)
        mark = _dict(Type=NameObject("/MCR"), MCID=NumberObject(3), **on)
        scope = _dict(O=NameObject("/Table"), Headers=ArrayObject([cell_id]))
        cell = element(row, "TD", mark, A=scope)
        link = page["/Annots"][0].get_object().indirect_reference or page["/Annots"].raw_get(0)
        whole = _dict(Type=NameObject("/OBJR"), Obj=link, **on)
        anchor = element(body, "Link", whole)
        link.get_object()[NameObject("/StructParent")] = NumberObject(100 + n)
        page[NameObject("/StructParents")] = NumberObject(n)
        nums.extend([NumberObject(n), ArrayObject([head, figure, header, cell])])
        names.extend([cell_id, header])
        nums.extend([NumberObject(100 + n), anchor])
    pairs = sorted(zip(nums[::2], nums[1::2], strict=True), key=lambda pair: pair[0])
    tree[NameObject("/ParentTree")] = _dict(Nums=ArrayObject(v for pair in pairs for v in pair))
    tree[NameObject("/IDTree")] = _dict(Names=names)
    writer.root_object[NameObject("/StructTreeRoot")] = root
    writer.root_object[NameObject("/MarkInfo")] = _dict(Marked=BooleanObject(True))
    writer.root_object[NameObject("/Lang")] = TextStringObject("en" if name == "Book" else "nb")
    writer.write(path)


def _read_tags(pdf: PdfReader) -> list[tuple[Any, ...]]:
    """(standard role, title of its page, alternative text) in reading order, after checking that
    every reference between the tree, the pages and the links agrees both ways."""
    tree = pdf.root_object["/StructTreeRoot"]
    roles = tree.get("/RoleMap", {})
    nums = tree["/ParentTree"]["/Nums"]
    assert list(nums[::2]) == sorted(set(nums[::2]))
    parents = dict(zip(nums[::2], list.__iter__(ArrayObject(nums[1::2])), strict=True))
    titles = {page.indirect_reference: page.extract_text().splitlines()[0] for page in pdf.pages}
    keys = {page.indirect_reference: page.get("/StructParents") for page in pdf.pages}
    ids = tree["/IDTree"]["/Names"]
    named = dict(zip(ids[::2], ids[1::2], strict=True))
    found: list[tuple[Any, ...]] = []

    def visit(ref: Any, parent: Any, page: Any) -> None:
        node = ref.get_object()
        assert node.raw_get("/P") == parent
        page = node.raw_get("/Pg") if "/Pg" in node else page
        role = roles.get(node["/S"], node["/S"])
        kids = node["/K"] if isinstance(node["/K"], ArrayObject) else [node.raw_get("/K")]
        for kid in list.__iter__(kids):
            item = kid.get_object()
            if "/S" in item if isinstance(item, DictionaryObject) else False:
                visit(kid, ref, page)
                continue
            on = item.raw_get("/Pg") if isinstance(item, DictionaryObject) else page
            if isinstance(item, DictionaryObject) and "/Obj" in item:
                assert item["/Obj"] in [a.get_object() for a in pdf_page(on)["/Annots"]]
                assert parents[item["/Obj"]["/StructParent"]] == ref
            else:
                mark = item["/MCID"] if isinstance(item, DictionaryObject) else item
                assert list.__getitem__(parents[keys[on]].get_object(), mark) == ref
            found.append((role, titles[on], node.get("/Alt")))
        if "/ID" in node:
            assert named[node["/ID"]] == ref
        attributes = node["/A"] if "/A" in node else {}
        for item in attributes if isinstance(attributes, ArrayObject) else [attributes]:
            for name in item.get_object().get("/Headers", []) if item else []:
                assert named[name].get_object().raw_get("/Pg") == on

    def pdf_page(ref: Any) -> Any:
        return next(page for page in pdf.pages if page.indirect_reference == ref)

    tops = tree["/K"] if isinstance(tree["/K"], ArrayObject) else [tree.raw_get("/K")]
    for top in list.__iter__(tops):
        for kid in list.__iter__(top.get_object()["/K"]):
            inner = kid.get_object()
            if inner["/S"] == "/Document":
                assert inner["/Lang"] == "nb"
                for each in list.__iter__(inner["/K"]):
                    visit(each, kid, None)
            else:
                visit(kid, top, None)
    return found


def _page(title: str, heading: str = "/H2") -> list[tuple[Any, ...]]:
    name, n = title.split()
    return [
        (heading, title, None),
        ("/Figure", title, f"{name} plan {n}"),
        ("/TH", title, None),
        ("/TD", title, None),
        ("/Link", title, None),
    ]


def test_an_inserted_page_makes_an_untagged_document_carry_its_tags(tmp_path: Path):
    _tagged(tmp_path / "plan.pdf", "Plan")
    _book(tmp_path / "book.pdf", ["Report", "Fees"])

    report = _edit(tmp_path, {"op": "insert", "from": "plan.pdf", "pages": "2", "at": 2})

    assert _read_tags(_out(tmp_path)) == _page("Plan 2")
    assert _out(tmp_path).root_object["/MarkInfo"]["/Marked"]
    assert "tags of the inserted pages" in report["receipt"]["allowed_consequences"]


def test_tags_of_an_inserted_page_join_the_documents_own_in_page_order(tmp_path: Path):
    _tagged(tmp_path / "plan.pdf", "Plan")
    _tagged(tmp_path / "book.pdf", "Book", pages=3)
    ops = [
        {"op": "insert", "from": "plan.pdf", "pages": "2,1", "at": 2},
        {"op": "move", "pages": "5", "to": 1},
    ]

    _edit(tmp_path, *ops)

    own = "/H1"
    assert _read_tags(_out(tmp_path)) == [
        *_page("Book 3", own),
        *_page("Book 1", own),
        *_page("Plan 2"),
        *_page("Plan 1"),
        *_page("Book 2", own),
    ]


def test_inserted_pages_moved_apart_are_each_read_in_their_place(tmp_path: Path):
    _tagged(tmp_path / "plan.pdf", "Plan")
    _tagged(tmp_path / "book.pdf", "Book")

    _edit(
        tmp_path,
        {"op": "insert", "from": "plan.pdf", "at": 2},
        {"op": "move", "pages": "3", "to": 4},
    )

    assert _read_tags(_out(tmp_path)) == [
        *_page("Book 1", "/H1"),
        *_page("Plan 1"),
        *_page("Book 2", "/H1"),
        *_page("Plan 2"),
    ]


@pytest.mark.parametrize("role", ["Div", "Table"])
def test_a_page_inside_a_group_is_read_among_its_parts(tmp_path: Path, role: str):
    """A group is opened for the page; a table that runs on past it is read whole."""
    _tagged(tmp_path / "plan.pdf", "Plan", pages=1)
    _tagged(tmp_path / "book.pdf", "Book")
    writer = PdfWriter(clone_from=tmp_path / "book.pdf")
    tree = writer.root_object["/StructTreeRoot"]
    body = tree.raw_get("/K")
    group = writer._add_object(_dict(S=NameObject("/Chapter"), P=body, K=body.get_object()["/K"]))
    for kid in list.__iter__(group.get_object()["/K"]):
        kid.get_object()[NameObject("/P")] = group
    tree["/RoleMap"][NameObject("/Chapter")] = NameObject(f"/{role}")
    body.get_object()[NameObject("/K")] = ArrayObject([group])
    writer.root_object[NameObject("/StructTreeRoot")] = tree  # allowed, though rarely written
    writer.write(tmp_path / "book.pdf")

    _edit(tmp_path, {"op": "insert", "from": "plan.pdf", "at": 2})

    first, plan, second = _page("Book 1", "/H1"), _page("Plan 1"), _page("Book 2", "/H1")
    expected = first + plan + second if role == "Div" else first + second + plan
    assert _read_tags(_out(tmp_path)) == expected


@pytest.mark.parametrize("top", ["Document", "none"])
def test_inserted_pages_keep_a_reading_order_that_is_not_the_page_order(tmp_path: Path, top: str):
    """The other document reads its second page first, below one element or right at the top."""
    _tagged(tmp_path / "plan.pdf", "Plan")
    _tagged(tmp_path / "book.pdf", "Book")
    writer = PdfWriter(clone_from=tmp_path / "plan.pdf")
    tree = writer.root_object["/StructTreeRoot"]
    body = tree["/K"]
    kids = list(list.__iter__(body["/K"]))
    kids = ArrayObject([*kids[len(kids) // 2 :], *kids[: len(kids) // 2]])
    body[NameObject("/K")] = kids
    if top == "none":
        tree[NameObject("/K")] = kids
        for kid in kids:
            kid.get_object()[NameObject("/P")] = tree.indirect_reference
    writer.write(tmp_path / "plan.pdf")

    _edit(tmp_path, {"op": "insert", "from": "plan.pdf", "at": 2})

    assert _read_tags(_out(tmp_path)) == [
        *_page("Book 1", "/H1"),
        *_page("Plan 2"),
        *_page("Plan 1"),
        *_page("Book 2", "/H1"),
    ]


def test_a_moved_page_is_read_where_it_now_is(tmp_path: Path):
    _tagged(tmp_path / "book.pdf", "Book", pages=3)

    _edit(tmp_path, {"op": "move", "pages": "1", "to": 3})

    assert _read_tags(_out(tmp_path)) == [
        part for n in (2, 3, 1) for part in _page(f"Book {n}", "/H1")
    ]


def test_an_untagged_page_of_a_tagged_file_goes_in_without_tags(tmp_path: Path):
    _tagged(tmp_path / "plan.pdf", "Plan")
    writer = PdfWriter(clone_from=tmp_path / "plan.pdf")
    writer.add_blank_page()
    writer.write(tmp_path / "plan.pdf")
    _book(tmp_path / "book.pdf", ["Report"])

    _edit(tmp_path, {"op": "insert", "from": "plan.pdf", "pages": "3"})

    assert not {"/StructTreeRoot", "/MarkInfo"} & set(_out(tmp_path).root_object)


def test_text_tagged_inside_a_form_the_page_draws_stays_tagged(tmp_path: Path):
    _tagged(tmp_path / "plan.pdf", "Plan")
    writer = PdfWriter(clone_from=tmp_path / "plan.pdf")
    page = writer.pages[0]
    form = page.get_contents().clone(writer, force_duplicate=True)
    form.set_data(b"/P <</MCID 0>> BDC 200 200 50 50 re f EMC")
    form.update(
        _dict(
            Subtype=NameObject("/Form"),
            BBox=ArrayObject(map(NumberObject, (0, 0, 595, 842))),
            StructParents=NumberObject(50),
        )
    )
    stamp = writer._add_object(form)
    page["/Resources"][NameObject("/XObject")] = _dict(Stamp=stamp)
    tree = writer.root_object["/StructTreeRoot"]
    mark = _dict(
        Type=NameObject("/MCR"), Pg=page.indirect_reference, Stm=stamp, MCID=NumberObject(0)
    )
    body = tree.raw_get("/K")
    stamped = _dict(S=NameObject("/P"), P=body, K=mark, ActualText=TextStringObject("Approved"))
    body.get_object()["/K"].append(writer._add_object(stamped))
    writer.write(tmp_path / "plan.pdf")
    _book(tmp_path / "book.pdf", ["Report"])

    _edit(tmp_path, {"op": "insert", "from": "plan.pdf", "pages": "1", "at": 1})

    out = _out(tmp_path)
    tree = out.root_object["/StructTreeRoot"]
    last = tree["/K"]["/K"][-1] if "/K" in tree["/K"] else tree["/K"][0]["/K"][-1]
    drawn = out.pages[0]["/Resources"]["/XObject"]["/Stamp"]
    assert last["/ActualText"] == "Approved" and last["/K"][0]["/Stm"] == drawn
    nums = tree["/ParentTree"]["/Nums"]
    owner = nums[list(nums[::2]).index(drawn["/StructParents"]) * 2 + 1][0]
    assert owner["/ActualText"] == "Approved"


def test_a_header_name_without_a_header_does_not_find_one_here(tmp_path: Path):
    _tagged(tmp_path / "plan.pdf", "Plan", pages=1)
    _tagged(tmp_path / "book.pdf", "Book", pages=2)
    writer = PdfWriter(clone_from=tmp_path / "plan.pdf")
    _cross_header(writer)
    writer.write(tmp_path / "plan.pdf")

    _edit(tmp_path, {"op": "insert", "from": "plan.pdf"})

    inserted = _out(tmp_path).root_object["/StructTreeRoot"]["/K"]["/K"][-1]
    assert inserted["/K"][2]["/K"][0]["/K"][1]["/A"][0]["/Headers"] == []


def _break_loop(writer: PdfWriter) -> None:
    body = writer.root_object["/StructTreeRoot"].raw_get("/K")
    body.get_object()["/K"].append(body)


def _break_owner(writer: PdfWriter) -> None:
    kids = writer.root_object["/StructTreeRoot"]["/K"]["/K"]
    kids[1].get_object()[NameObject("/K")] = NumberObject(0)


def _break_target(writer: PdfWriter) -> None:
    kids = writer.root_object["/StructTreeRoot"]["/K"]["/K"]
    kids[3].get_object()["/K"][0][NameObject("/Obj")] = writer._add_object(_dict())


def _cross_header(writer: PdfWriter) -> None:
    kids = writer.root_object["/StructTreeRoot"]["/K"]["/K"]
    cell = kids[2]["/K"][0]["/K"][1]
    cell["/A"][NameObject("/Headers")] = ArrayObject([TextStringObject("cell2")])


def _cross_reference(writer: PdfWriter) -> None:
    kids = writer.root_object["/StructTreeRoot"]["/K"]["/K"]
    kids[0].get_object()[NameObject("/Ref")] = ArrayObject([list.__getitem__(kids, 4)])


def _break_kid(writer: PdfWriter) -> None:
    writer.root_object["/StructTreeRoot"]["/K"]["/K"].append(NullObject())


@pytest.mark.parametrize(
    "damage, reason",
    [
        (_break_loop, "structure tree is damaged"),
        (_break_owner, "two tags claim one part"),
        (_break_target, "an object that is not on the page"),
        (_break_kid, "structure tree is damaged"),
        (_cross_header, "a table cell's header is on a page that does not go with it"),
        (_cross_reference, "a part refers to one on a page that does not go with it"),
        (None, "they use /AF"),
    ],
)
def test_tags_that_cannot_be_carried_stop_the_insert(tmp_path: Path, damage: Any, reason: str):
    _tagged(tmp_path / "plan.pdf", "Plan", extra="" if damage else "/AF")
    if damage:
        writer = PdfWriter(clone_from=tmp_path / "plan.pdf")
        damage(writer)
        writer.write(tmp_path / "plan.pdf")
    _book(tmp_path / "book.pdf", ["Report"])

    assert reason in _refusal(tmp_path, {"op": "insert", "from": "plan.pdf", "pages": "1"})
