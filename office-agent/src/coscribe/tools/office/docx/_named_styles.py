"""The styles a writer asks for by name (a list item, a heading, the body text, a table's grid),
in a document that may not define them: Word leaves out of a file the built-in styles nobody has
used, and calls them by other names in some programs' files.

The document's own style is used where it has one, under any name, and never changed. Otherwise
Word's built-in style is added, made to look like what the document already holds."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from copy import deepcopy
from typing import Any, NamedTuple
from xml.sax.saxutils import quoteattr

from ._section_headings import UnclearOutline, paragraph_levels

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# The built-in style's names in the languages of Word, and what people call their own.
_LIST_NAME = re.compile(
    r"list|bullet|number|aufz|nummer|puce|num[eé]r|viñet|elenc|punt|marcador|opsomming|lijst"
    r"|маркир|нумер|спис|列表|清单|清單|项目符号|項目符號|编号|編號|箇条書|番号|段落番号|글머리|번호|목록",
    re.IGNORECASE,
)
_DEEPER = re.compile(r"[2-9]\s*$")
# A list's own numbers. "%1.%2" or "Article %1" counts something else, such as clauses.
_PLAIN_NUMBERS = {"%1", "%1.", "%1)", "(%1)", "%1、", "%1．", "（%1）", "%1）"}
ADDED = re.compile(r"normal|table grid|list bullet|list number|(heading|toc) \d", re.IGNORECASE)
_LIST_INDENT = 360  # twips, where Word's own List Bullet hangs
_HEADING_SCALE = {1: 1.45, 2: 1.2, 3: 1.1}


class ListStyle(NamedTuple):
    style: Any
    num_id: int
    # The style itself has no marker, so each paragraph needs the numbering of its own.
    unmarked: bool


class _Example(NamedTuple):
    """How the document already writes such a list: its first item's numbering, style, indent."""

    num_id: int
    style: Any
    indent: Any


def _parse(xml: str) -> Any:
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    return parse_xml(re.sub(r"^<w:\w+", rf"\g<0> {nsdecls('w')}", xml))


def _val(parent: Any, path: str) -> str:
    node = parent.find("/".join(_W + name for name in path.split("/")))
    return "" if node is None else node.get(_W + "val") or ""


def _is_paragraph_style(style: Any) -> bool:
    return bool(style.type == 1)  # WD_STYLE_TYPE.PARAGRAPH


def _named(document: Any, name: str, kind: int = 1) -> Any:
    for style in document.styles:
        names = [_val(style.element, "name"), *_val(style.element, "aliases").split(",")]
        if style.type == kind and name.casefold() in (n.strip().casefold() for n in names):
            return style
    return None


def _chain(style: Any) -> list[Any]:
    """The style and those it is based on."""
    found: list[Any] = []
    while style is not None and all(style.element is not s.element for s in found):
        found.append(style)
        style = style.base_style
    return found


def _add(document: Any, style_id: str, xml: str) -> Any:
    used = {style.style_id for style in document.styles}
    unique, suffix = style_id, 1
    while unique in used:
        suffix += 1
        unique = f"{style_id}_{suffix}"
    element = _parse(xml)
    element.set(_W + "styleId", unique)
    document.styles.element.append(element)
    return next(s for s in document.styles if s.element is element)


def body_style(document: Any) -> Any:
    """Normal, whatever the document calls it."""
    from docx.enum.style import WD_STYLE_TYPE

    return (
        _named(document, "Normal")
        or document.styles.default(WD_STYLE_TYPE.PARAGRAPH)
        or _add(
            document,
            "Normal",
            '<w:style w:type="paragraph" w:default="1"><w:name w:val="Normal"/><w:qFormat/>'
            "</w:style>",
        )
    )


def table_grid(document: Any) -> Any:
    from docx.enum.style import WD_STYLE_TYPE

    if (own := _named(document, "Table Grid", WD_STYLE_TYPE.TABLE)) is not None:
        return own
    base = document.styles.default(WD_STYLE_TYPE.TABLE)
    based_on = f"<w:basedOn w:val={quoteattr(base.style_id)}/>" if base is not None else ""
    border = 'w:val="single" w:sz="4" w:space="0" w:color="auto"'
    sides = "".join(
        f"<w:{side} {border}/>" for side in ("top", "left", "bottom", "right", "insideH", "insideV")
    )
    return _add(
        document,
        "TableGrid",
        f'<w:style w:type="table"><w:name w:val="Table Grid"/>{based_on}'
        '<w:uiPriority w:val="39"/><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/>'
        f"</w:pPr><w:tblPr><w:tblBorders>{sides}</w:tblBorders><w:tblCellMar>"
        '<w:left w:w="108" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar>'
        "</w:tblPr></w:style>",
    )


def _indent(document: Any, left: int, hanging: int) -> str:
    """An indent that holds over the body text's. One given in characters, as Chinese body text
    has for its first line, would win over a hanging indent in twips."""
    chars = {
        name
        for style in _chain(body_style(document))
        for ind in style.element.iterfind(f"{_W}pPr/{_W}ind")
        for name in ("leftChars", "firstLineChars", "hangingChars")
        if ind.get(_W + name)
    }
    zero = "".join(f' w:{name}="0"' for name in sorted(chars))
    first = f'w:hanging="{hanging}"' if hanging else 'w:firstLine="0"'
    return f'<w:ind w:left="{left}" {first}{zero}/>'


def heading_style(document: Any, level: int, body_size: float) -> Any:
    if (own := _named(document, f"heading {level}")) is not None:
        return own
    outlined = [
        style
        for style in document.styles
        if _is_paragraph_style(style)
        and _val(style.element, "pPr/outlineLvl") == str(level - 1)
        and not re.match(r"heading \d|toc", style.name or "", re.IGNORECASE)
    ]
    if outlined:
        return outlined[0]
    body = quoteattr(body_style(document).style_id)
    size = round(body_size * _HEADING_SCALE.get(level, 1.0) * 2)
    look = _parse(f'<w:rPr><w:b/><w:bCs/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr>')
    # The face and colour of the document's own headings, from the nearest one.
    near = [_named(document, f"heading {n}") for n in [*range(level - 1, 0, -1), level + 1]]
    model = next((style for style in near if style is not None), None)
    if model is not None:
        for tag, after in (("color", _W + "bCs"), ("rFonts", None)):
            if (part := model.element.find(f"{_W}rPr/{_W}{tag}")) is None:
                continue
            if after:
                look.find(after).addnext(deepcopy(part))
            else:
                look.insert(0, deepcopy(part))
    style = _add(
        document,
        f"Heading{level}",
        f'<w:style w:type="paragraph"><w:name w:val="heading {level}"/>'
        f'<w:basedOn w:val={body}/><w:next w:val={body}/><w:uiPriority w:val="9"/><w:qFormat/>'
        '<w:pPr><w:keepNext/><w:keepLines/><w:spacing w:before="240" w:after="80"/>'
        f'{_indent(document, 0, 0)}<w:outlineLvl w:val="{level - 1}"/></w:pPr></w:style>',
    )
    style.element.append(look)
    return style


def _numbering(document: Any) -> Any:
    """The root of the numbering part, made when the document has none."""
    from docx.opc.constants import CONTENT_TYPE, RELATIONSHIP_TYPE
    from docx.opc.packuri import PackURI
    from docx.parts.numbering import NumberingPart

    main = document.part
    try:
        return main.part_related_by(RELATIONSHIP_TYPE.NUMBERING).element
    except KeyError:
        pass
    folder = main.partname.baseURI.rstrip("/")
    used = {str(part.partname) for part in main.package.iter_parts()}
    name, suffix = f"{folder}/numbering.xml", 1
    while name in used:
        suffix += 1
        name = f"{folder}/numbering{suffix}.xml"
    root = _parse("<w:numbering/>")
    part = NumberingPart(PackURI(name), CONTENT_TYPE.WML_NUMBERING, root, main.package)
    main.relate_to(part, RELATIONSHIP_TYPE.NUMBERING)
    return root


def _abstract(document: Any, num_id: str) -> Any:
    """The definition a list number leads to, or None."""
    from docx.opc.constants import RELATIONSHIP_TYPE

    try:
        root = document.part.part_related_by(RELATIONSHIP_TYPE.NUMBERING).element
    except KeyError:
        return None
    for num in root.iterfind(_W + "num"):
        if num.get(_W + "numId") == num_id:
            wanted = _val(num, "abstractNumId")
            for abstract in root.iterfind(_W + "abstractNum"):
                if abstract.get(_W + "abstractNumId") == wanted:
                    return _defined(root, abstract)
    return None


def _defined(root: Any, abstract: Any) -> Any:
    """The definition with the levels: one made from a list style only names that style."""
    if named := _val(abstract, "numStyleLink"):
        for other in root.iterfind(_W + "abstractNum"):
            if _val(other, "styleLink") == named:
                return other
    return abstract


def list_definitions(document: Any) -> set[str]:
    """The lists of the document and the definitions they lead to, as the comparison names them."""
    from docx.opc.constants import RELATIONSHIP_TYPE

    try:
        root = document.part.part_related_by(RELATIONSHIP_TYPE.NUMBERING).element
    except KeyError:
        return set()
    lists = root.findall(_W + "num")
    return {f"list {num.get(_W + 'numId')}" for num in lists} | {
        f"numbering {_val(num, 'abstractNumId')}" for num in lists
    }


def _first_level(abstract: Any) -> Any:
    for level in abstract.iterfind(_W + "lvl"):
        if level.get(_W + "ilvl") == "0":
            return level
    return None


def _ordered(abstract: Any) -> bool | None:
    """Whether the first level counts or is a bullet; None for anything else."""
    level = _first_level(abstract)
    if level is None:
        return None
    if _val(level, "numFmt") == "bullet":
        return False
    plain = _val(level, "lvlText").strip() in _PLAIN_NUMBERS
    return True if plain and _val(level, "numFmt") in ("", "decimal") else None


def _is_heading(level_of: Callable[[Any], int | None], style: Any) -> bool:
    """Whether text in this style is a heading, which a list item must not become."""
    if style is None:
        return False
    item = _parse(f"<w:p><w:pPr><w:pStyle w:val={quoteattr(style.style_id)}/></w:pPr></w:p>")
    try:
        return level_of(item) is not None
    except UnclearOutline:
        return True


def _style_number(style: Any) -> tuple[str, str]:
    """The list number and level a paragraph takes from its style."""
    for each in _chain(style):
        if number := _val(each.element, "pPr/numPr/numId"):
            return number, _val(each.element, "pPr/numPr/ilvl") or "0"
    return "", "0"


class ListStyles:
    """Read the document before its text is cleared or added to: its own lists are the model."""

    def __init__(self, document: Any) -> None:
        self._document = document
        self._found: dict[bool, ListStyle] = {}
        self._made: set[int] = set()
        self._apart: dict[int, int] = {}
        self._used = Counter(p.style.style_id for p in document.paragraphs if p.style is not None)
        self._level_of = paragraph_levels(document)
        self._examples = self._read_examples()
        self._blank = next(document.element.body.iter(_W + "p"), None) is None

    def _read_examples(self) -> dict[bool, _Example]:
        found: dict[bool, _Example] = {}
        for paragraph in self._document.paragraphs:
            number, depth = _style_number(paragraph.style)
            if own := _val(paragraph._p, "pPr/numPr/numId"):
                number, depth = own, _val(paragraph._p, "pPr/numPr/ilvl") or "0"
            abstract = _abstract(self._document, number) if number and depth == "0" else None
            ordered = None if abstract is None else _ordered(abstract)
            if ordered is None or ordered in found:
                continue
            if _is_heading(self._level_of, paragraph.style):
                continue
            try:
                if self._level_of(paragraph._p) is not None:
                    continue
            except UnclearOutline:
                continue
            indent = paragraph._p.find(f"{_W}pPr/{_W}ind")
            if indent is None:
                indent = _first_level(abstract).find(f"{_W}pPr/{_W}ind")
            found[ordered] = _Example(int(number), paragraph.style, deepcopy(indent))
        return found

    def get(self, ordered: bool) -> ListStyle:
        if ordered not in self._found:
            self._found[ordered] = self._own(ordered) or self._added(ordered)
        return self._found[ordered]

    def restarted(self, num_id: int) -> int:
        """A new numbered list that starts at 1. It shares no definition with a list the document
        already has: one definition is one count, so the items after the new list would go on
        from it."""
        root = _numbering(self._document)
        if num_id not in self._apart:
            shared = _abstract(self._document, str(num_id))
            mine = self._blank or num_id in self._made
            self._apart[num_id] = num_id if mine else self._add_list(deepcopy(shared))
        num = root.add_num(root.num_having_numId(self._apart[num_id]).abstractNumId.val)
        num.add_lvlOverride(ilvl=0).add_startOverride(1)
        return int(num.numId)

    def _own(self, ordered: bool) -> ListStyle | None:
        built_in = _named(self._document, "List Number" if ordered else "List Bullet")
        if built_in is not None:
            number, _ = _style_number(built_in)
            if number and _abstract(self._document, number) is not None:
                return ListStyle(built_in, int(number), False)
            return ListStyle(built_in, self._new_list(ordered), True)
        named = []
        for style in self._document.styles:
            if not _is_paragraph_style(style) or not _LIST_NAME.search(style.name or ""):
                continue
            number, depth = _style_number(style)
            abstract = _abstract(self._document, number) if number and depth == "0" else None
            if abstract is None or _ordered(abstract) is not ordered:
                continue
            if not _DEEPER.search(style.name or "") and not _is_heading(self._level_of, style):
                named.append(ListStyle(style, int(number), False))
        return max(named, key=lambda s: self._used[s.style.style_id], default=None)

    def _added(self, ordered: bool) -> ListStyle:
        document = self._document
        name = "List Number" if ordered else "List Bullet"
        example = self._examples.get(ordered) or self._examples.get(not ordered)
        base = (example.style if example else None) or body_style(document)
        number = self._new_list(ordered)
        # Beside its place in the numbering: a program may let the base style's indent win.
        indent = _first_level(_abstract(document, str(number))).find(f"{_W}pPr/{_W}ind")
        together = "" if example else "<w:contextualSpacing/>"
        style = _add(
            document,
            name.replace(" ", ""),
            f'<w:style w:type="paragraph"><w:name w:val="{name}"/>'
            f"<w:basedOn w:val={quoteattr(base.style_id)}/>"
            '<w:uiPriority w:val="99"/><w:unhideWhenUsed/>'
            f'<w:pPr><w:numPr><w:numId w:val="{number}"/></w:numPr>{together}</w:pPr></w:style>',
        )
        if indent is not None:
            style.element.find(f"{_W}pPr/{_W}numPr").addnext(deepcopy(indent))
        return ListStyle(style, number, False)

    def _new_list(self, ordered: bool) -> int:
        """A list definition of our own, a copy of the one the document uses for such lists."""
        example = self._examples.get(ordered)
        if example is not None:
            abstract = deepcopy(_abstract(self._document, str(example.num_id)))
            _set_indent(_first_level(abstract), example.indent)
            if (start := _first_level(abstract).find(_W + "start")) is not None:
                start.set(_W + "val", "1")
        else:
            abstract = self._plain_list(ordered)
        return self._add_list(abstract)

    def _add_list(self, abstract: Any) -> int:
        root = _numbering(self._document)
        for tag in ("nsid", "tmpl", "name", "styleLink", "numStyleLink"):
            for node in abstract.findall(_W + tag):
                abstract.remove(node)
        for linked in abstract.findall(f"{_W}lvl/{_W}pStyle"):
            linked.getparent().remove(linked)
        used = [int(n.get(_W + "abstractNumId")) for n in root.iterfind(_W + "abstractNum")]
        ident = max(used, default=-1) + 1
        abstract.set(_W + "abstractNumId", str(ident))
        root.insert_element_before(abstract, "w:num", "w:numIdMacAtCleanup")
        number = int(root.add_num(ident).numId)
        self._made.add(number)
        return number

    def _plain_list(self, ordered: bool) -> Any:
        levels = "".join(
            f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/>'
            f'<w:numFmt w:val="{"decimal" if ordered else "bullet"}"/>'
            f'<w:lvlText w:val="{f"%{i + 1}." if ordered else "•"}"/><w:lvlJc w:val="left"/>'
            f"<w:pPr>{_indent(self._document, _LIST_INDENT * (i + 1), _LIST_INDENT)}</w:pPr>"
            "</w:lvl>"
            for i in range(9)
        )
        abstract = _parse(
            f'<w:abstractNum><w:multiLevelType w:val="hybridMultilevel"/>{levels}</w:abstractNum>'
        )
        other = self._examples.get(not ordered)
        if other is not None:
            _set_indent(_first_level(abstract), other.indent)
        return abstract


def _set_indent(level: Any, indent: Any) -> None:
    """A list's own indent on its numbering level, where every program reads it."""
    if indent is None:
        return
    ppr = level.find(_W + "pPr")
    if ppr is None:
        ppr = _parse("<w:pPr/>")
        before = level.find(_W + "rPr")
        if before is None:
            level.append(ppr)
        else:
            before.addprevious(ppr)
    old = ppr.find(_W + "ind")
    if old is None:
        ppr.append(deepcopy(indent))
    else:
        old.getparent().replace(old, deepcopy(indent))
