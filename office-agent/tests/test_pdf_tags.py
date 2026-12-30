"""Logical reading order is independent of the order in which a tagged PDF paints text."""

from hashlib import sha256
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pytest
from coscribe_pdf import PDFIUM_LOCK
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, BooleanObject, DictionaryObject, NameObject, NumberObject
from reportlab.pdfgen.canvas import Canvas

from coscribe.tools.office.document_tools import build_document_tools

TEXT = [
    ["Previous heading", "Count the crates", "Sign the receipt"],
    ["Dispatch heading", "Check the seal", "Log the delivery"],
]
ROLES = ["/H1", "/P", "/P"]


def _sample(root: Path, broken: bool = False) -> Path:
    source = root / "tagged-dispatch-handbook.pdf"
    canvas = Canvas(str(source), pagesize=(720, 480), pdfVersion=(1, 7))
    for lines in TEXT:
        for i in (0, 2, 1):
            canvas.addLiteral(f"{ROLES[i]} <</MCID {i}>> BDC")
            canvas.drawString(72, 400 - 40 * i, lines[i])
            canvas.addLiteral("EMC")
        canvas.showPage()
    canvas.save()
    writer = PdfWriter(clone_from=source)

    def node(kind: str, **fields: Any) -> Any:
        obj = DictionaryObject({NameObject("/Type"): NameObject(kind)})
        for key, value in fields.items():
            obj[NameObject("/" + key)] = value
        return writer._add_object(obj)

    nums = ArrayObject()
    tree = node("/StructTreeRoot", ParentTree=node("/NumberTree", Nums=nums))
    writer.root_object[NameObject("/StructTreeRoot")] = tree
    writer.root_object[NameObject("/MarkInfo")] = DictionaryObject(
        {NameObject("/Marked"): BooleanObject(True)}
    )
    sections = ArrayObject()
    doc = node("/StructElem", S=NameObject("/Document"), P=tree, K=sections)
    tree.get_object()[NameObject("/K")] = doc
    for key, page in enumerate(writer.pages):
        page[NameObject("/StructParents")] = NumberObject(key)
        kids = ArrayObject()
        sect = node("/StructElem", S=NameObject("/Sect"), P=doc, Pg=page.indirect_reference, K=kids)
        sections.append(sect)
        for i, role in enumerate(ROLES):
            kids.append(node("/StructElem", S=NameObject(role), P=sect, K=NumberObject(i)))
        parents = ArrayObject(kids)
        if broken and key == 1:
            parents.reverse()
        nums.extend([NumberObject(key), parents])
    writer.write(source)
    return source


def _inspect(path: Path, keys: list[int]) -> list[bytes]:
    pdf = PdfReader(path)
    assert pdf.root_object["/MarkInfo"]["/Marked"]
    tree = pdf.root_object["/StructTreeRoot"]
    sections = tree["/K"]["/K"]
    nums = tree["/ParentTree"]["/Nums"]
    assert [p["/StructParents"] for p in pdf.pages] == keys
    assert [s.get_object().get("/Pg") for s in sections] == [
        p.indirect_reference for p in pdf.pages
    ]
    assert list(nums[::2]) == keys
    for i, key in enumerate(keys):
        page = pdf.pages[i]
        assert page.extract_text().splitlines() == [TEXT[key][j] for j in (0, 2, 1)]
        assert [
            args[1]["/MCID"] for args, op in page.get_contents().operations if op == b"BDC"
        ] == [0, 2, 1]
        leaves = sections[i].get_object()["/K"]
        assert all("/Pg" not in leaf.get_object() for leaf in leaves)
        assert [(k.get_object()["/S"], k.get_object()["/K"]) for k in leaves] == list(
            zip(ROLES, range(3), strict=True)
        )
        assert list(nums[2 * i + 1].get_object()) == list(leaves)
        assert all(k.get_object().get("/P") == sections[i] for k in leaves)
    with PDFIUM_LOCK, pdfium.PdfDocument(path) as rendered:
        return [p.render().to_pil().tobytes() for p in rendered]


@pytest.mark.parametrize(
    "op,keys",
    [
        ({"op": "keep", "pages": "2"}, [1]),
        ({"op": "keep", "pages": "1-2"}, [0, 1]),
        ({"op": "properties", "title": "Dispatch"}, [0, 1]),
    ],
)
def test_tagged_dispatch(tmp_path: Path, op: dict[str, str], keys: list[int]):
    source = _sample(tmp_path)
    digest = sha256(source.read_bytes()).digest()
    pixels = _inspect(source, [0, 1])
    edit = next(t for t in build_document_tools(tmp_path) if t.__name__ == "EditPdf")
    edit(path=source.name, ops=[op], save_as="one.pdf")
    assert sha256(source.read_bytes()).digest() == digest
    output = tmp_path / "one.pdf"
    assert _inspect(output, keys) == [pixels[k] for k in keys]
    if "title" in op:
        assert PdfReader(output).metadata.title == op["title"]


def test_bad_parent_mapping_never_publishes(tmp_path: Path):
    source = _sample(tmp_path, broken=True)
    original = source.read_bytes()
    edit = next(t for t in build_document_tools(tmp_path) if t.__name__ == "EditPdf")
    target = tmp_path / "one.pdf"
    for existing in (False, True):
        if existing:
            target.write_bytes(b"previous")
        with pytest.raises(ValueError, match="tagged PDF"):
            edit(path=source.name, ops=[{"op": "keep", "pages": "2"}], save_as=target.name)
        assert source.read_bytes() == original
        if existing:
            assert target.read_bytes() == b"previous"
        else:
            assert not target.exists()
