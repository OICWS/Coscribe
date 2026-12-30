"""What an Office file's XML keeps beside the words on its pages, for `removal_check`: what was
typed into a dialog, a field's code, a link's target, who signed a change."""

from __future__ import annotations

import re
import textwrap
from collections.abc import Iterator, Sequence
from typing import Any

_AREA = r"\$?[A-Z]{1,3}\$?\d*(?::\$?[A-Z]{1,3}\$?\d*)?"
_CELLS = rf"(?:(?:'(?:[^']|'')+'|[\w.]+)!(?:{_AREA}|\$?\d+:\$?\d+|#REF!)|{_AREA}|#REF!)"
_REFERENCE = re.compile(rf"=?{_CELLS}(?:,{_CELLS})*")
_PLAIN_FIELD = re.compile(
    r"(?:TOC|TOA|INDEX|PAGE|NUMPAGES|SECTION|SECTIONPAGES|SEQ|REF|PAGEREF|NOTEREF|STYLEREF|DATE"
    r"|TIME|CREATEDATE|SAVEDATE|PRINTDATE|EDITTIME|NUMWORDS|NUMCHARS|FORM\w+|SYMBOL|EQ|LISTNUM"
    r"|HYPERLINK \\l)\b|=",
    re.IGNORECASE,
)
# What is typed into a dialog and no page, sheet or slide shows: its label and its attributes.
_CHOICES = ("choices of a form field", ("displayText", "value", "val"))
DIALOGS = {
    "dataValidation": (
        "choices or message of a cell",
        ("promptTitle", "prompt", "errorTitle", "error"),
    ),
    "definedName": ("text kept under a name", ("comment", "description")),
    "dropDownList": _CHOICES,
    "comboBox": _CHOICES,
    "ddList": _CHOICES,
    "textInput": ("default text of a form field", ("val",)),
    "helpText": ("help of a form field", ("val",)),
    "statusText": ("help of a form field", ("val",)),
    "alias": ("title of a form field", ("val",)),
    "tag": ("tag", ("val",)),
    "tblCaption": ("table description", ("val",)),
    "tblDescription": ("table description", ("val",)),
    "table": ("table description", ("altText", "altTextSummary", "comment")),
    "hyperlink": ("tip of a link", ("tooltip",)),
    "hlinkClick": ("tip of a link", ("tooltip",)),
    "scenario": ("scenario", ("name", "comment", "user", "val")),
    "textpath": ("watermark", ("string",)),
    "signatureline": (
        "signature line",
        ("suggestedsigner", "suggestedsigner2", "suggestedsigneremail"),
    ),
    "connectString": ("mail merge source", ("val",)),
    "query": ("mail merge source", ("val",)),
    "connection": (
        "data connection",
        (
            *("name", "description", "sourceFile", "connection", "command", "serverCommand"),
            *("url", "post", "string"),
        ),
    ),
    "customWorkbookView": ("saved view", ("name",)),
    "section": ("section of slides", ("name",)),
    "custShow": ("custom slide show", ("name",)),
    "filter": ("saved filter", ("val",)),
    "customFilter": ("saved filter", ("val",)),
    "sortCondition": ("saved sort order", ("customList",)),
    "cfRule": ("rule for a cell's look", ("text",)),
    "calculatedItem": ("formula of a pivot table", ("formula",)),
    "cacheField": ("formula of a pivot table", ("caption", "formula")),
    "dataField": ("caption of a pivot table", ("name",)),
    "pivotTableDefinition": (
        "caption of a pivot table",
        (
            *("dataCaption", "rowHeaderCaption", "colHeaderCaption", "grandTotalCaption"),
            *("missingCaption", "errorCaption"),
        ),
    ),
    "slicer": ("caption of a slicer", ("caption",)),
    "timeline": ("caption of a timeline", ("caption",)),
    "fileSharing": ("who protected the file", ("userName",)),
    "mailSubject": ("subject of a mail merge", ("val",)),
}
# Two words, an address, Chinese or a phone number: what a person writes and a program's own values
# are not.
_WORDS = re.compile(
    r"[^\W\d_]{2,}[ ,].*[^\W\d_]{2,}|@|[\u4e00-\u9fff]"
    r"|(?<![\w.-])\+?\(?\d{2,4}\)?[ -]\d{3,4}[ -]\d{3,4}(?![\w.-])"
)
# Fonts, styles, themes, layouts and formats, whose names a program gives, and sheets and field
# codes, which are read elsewhere.
_GIVEN = frozenset(
    "theme themeFamily clrScheme fontScheme fmtScheme extraClrScheme custClr font latin ea cs sym"
    " buFont rFonts mathFont lsdException tblStyle cellStyle tableStyle cSld sheet fldSimple"
    " Relationship Override Default".split()
)
# A number's pattern shows what stands in quotation marks, behind a backslash, or as a space or a
# line. The character after _ or * is a width or a filling.
_SHOWN = re.compile(r'[_*].|((?:"[^"]*"|\\.|[ -])+)', re.DOTALL)
_QUOTING = re.compile(r'"([^"]*)"|\\(.)', re.DOTALL)
_IN_LIST_NUMBER = re.compile(r"([^%]+)(?:%\d)?")
# The same as `_GIVEN` for one attribute: a shape's name, a style's.
_GIVEN_HERE = frozenset({("cNvPr", "name"), ("docPr", "name"), ("name", "val")})
# The elements whose text the reader or the rest of the scan gives, and references to cells.
_TEXTS = frozenset(
    "t v f delText instrText lpstr formula formula1 formula2 definedName sheetName".split()
)
# How an old drawing looks.
_CODE = frozenset({"style", "gfxdata", "path", "eqn", "Ignorable", "Requires"})


_LAYOUT = re.compile(r"ppt/(?:slideLayouts|(?:slide|notes|handout)Masters)/")
# PowerPoint's own words for an empty place, in English and Chinese.
_OWN_PROMPT = re.compile(
    r"(?:Click (?:here |icon )?to (?:edit|add) |Edit )?(?:the )?(?:Master )?"
    r"(?:sub)?(?:title|text|picture|content|notes)(?: styles?)?"
    r"|(?:Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth) level"
    r"|(?:(?:单击|点击)(?:此处|图标)?)?(?:编辑|添加)?(?:母版)?(?:副标题|标题|文本|图片|内容)(?:样式)?"
    r"|(?:第)?[二三四五六七八九]级|署名|编号",
    re.IGNORECASE,
)


def local_name(node: Any) -> str:
    tag = getattr(node, "tag", None)
    return tag.rpartition("}")[2] if isinstance(tag, str) else ""


def attribute(node: Any, names: Sequence[str]) -> str:
    return next((v for k, v in node.items() if k.rpartition("}")[2] in names and v.strip()), "")


def _unquoted(shown: str) -> str:
    return _QUOTING.sub(lambda said: said[1] or said[2] or "", shown)


def as_shown(pattern: str, joint: str) -> str:
    """A number's pattern with its words as they are shown, and `joint` where they meet a digit."""
    return _SHOWN.sub(lambda said: joint + _unquoted(said[1] or "") + joint, pattern)


def _in_pattern(kind: str, name: str, value: str) -> list[str] | None:
    """The words in the pattern of a number or of a numbered list, such as "Client "0 or
    Client %1; None for what is no pattern."""
    if kind == "lvlText":
        return _IN_LIST_NUMBER.findall(value)
    if name == "formatCode":
        return [_unquoted(shown) for shown in _SHOWN.findall(value)]
    return None


def loose_words(root: Any) -> Iterator[str]:
    """The attributes and texts that read like words and are not known to be read elsewhere or to
    be a program's own, so that a place no table here names is still listed."""
    for node in () if local_name(root) in ("Properties", "coreProperties") else root.iter():
        kind = local_name(node)
        if not kind or kind in _GIVEN or (kind == "tag" and node.get("name")):
            continue
        text = [] if len(node) or kind in _TEXTS else [(kind, node.text or "")]
        for key, value in [*node.items(), *text]:
            name = key.rpartition("}")[2]
            if (pattern := _in_pattern(kind, name, value)) is not None:
                texts = (" ".join(text.split()) for text in pattern)
                yield from (
                    text
                    for text in texts
                    if re.search(r"[^\W\d_]{3}|\d{7}", text) or _WORDS.search(text)
                )
                continue
            own = name in _CODE or (kind, name) in _GIVEN_HERE
            if not own and _WORDS.search(value):
                yield " ".join(value.split())


def words_in(node: Any) -> str:
    return " ".join("".join(node.itertext()).split())


def given_names(root: Any) -> Iterator[str]:
    """What the user called a bookmark, a protected range or the cells of one sheet, whose names
    the reader leaves out. Names of shapes, styles and layouts
    stay out: a program gives nearly all of them, thousands in our real files."""
    for node in root.iter():
        kind = local_name(node)
        one_sheet = kind == "definedName" and node.get("localSheetId") is not None
        if one_sheet or kind in ("bookmarkStart", "protectedRange"):
            name = attribute(node, ("name",))
            # Word's own bookmarks start with a line, Excel's own names with _xlnm.
            if name and not name.startswith("_xlnm." if one_sheet else "_"):
                yield name


def paragraphs(root: Any) -> Iterator[tuple[Any, list[str]]]:
    """Each paragraph with its own texts, without those of a text box anchored in it."""
    texts: dict[Any, list[str]] = {}
    for node in root.iter():
        if local_name(node) == "t" and node.text:
            up = next((up for up in node.iterancestors() if local_name(up) == "p"), None)
            if up is not None:
                texts.setdefault(up, []).append(node.text)
    yield from texts.items()


def other_version(paragraph: Any) -> Any:
    """What Word and PowerPoint show in place of a text that they keep for older programs, or None
    for one that is shown itself."""
    for up in paragraph.iterancestors():
        if local_name(up) == "Fallback":
            return next((n for n in up.getparent() if local_name(n) == "Choice"), None)
    return None


def unused_texts(parts: Sequence[tuple[str, Any]]) -> Iterator[tuple[str, str]]:
    """The texts a workbook still stores although no cell shows them any more."""
    own = [(name, root) for name, root in parts if root is not None and " > " not in name]
    used = {
        words_in(cell)
        for _, root in own
        if local_name(root) == "worksheet"
        for cell in root.iter()
        if local_name(cell) == "c" and cell.get("t") == "s"
    }
    for name, root in own:
        if local_name(root) == "sst":
            for number, text in enumerate(root):
                if (
                    str(number) not in used
                    and local_name(text) == "si"
                    and (said := words_in(text))
                ):
                    yield name, f"[text that no cell shows any more] {said}"


def is_prompt(node: Any) -> bool:
    """Whether a text only tells what to type into an empty place of a layout. The words in a
    layout's header and footer are printed as they are."""
    shape = next((up for up in node.iterancestors() if local_name(up) == "sp"), None)
    # Looking only where the place is named keeps a shape of many paragraphs fast.
    about = (inner for part in ([] if shape is None else shape[:1]) for inner in part)
    places = (
        n for inner in about if local_name(inner) == "nvPr" for n in inner if local_name(n) == "ph"
    )
    return any(place.get("type") not in ("ftr", "hdr") for place in places)


def prompts(parts: Sequence[tuple[str, Any]]) -> list[str]:
    """What the empty places of the layouts say, all but PowerPoint's own words for them. Each text
    comes once, since every layout repeats those of its master."""
    said = (
        words_in(node)
        for name, root in parts
        if root is not None and _LAYOUT.search(name)
        for node in root.iter()
        if local_name(node) == "p" and is_prompt(node)
    )
    own = [w for w in dict.fromkeys(said) if re.search(r"[^\W\d_]|\d{7}", w)]
    return textwrap.wrap(" | ".join(w for w in own if not _OWN_PROMPT.fullmatch(w)), 150)


def _hides(look: Any) -> bool | None:
    """Whether a run or a style says that its text is hidden, or None where it says nothing."""
    said = next((n for n in look if local_name(n) == "rPr"), ())
    hides = next((n for n in said if local_name(n) == "vanish"), None)
    return None if hides is None else attribute(hides, ("val",)) not in ("0", "false", "off")


def _hiding_styles(root: Any) -> set[str]:
    """The styles that hide their text, also through the style they are based on. The standard
    paragraph style goes by an empty name too."""
    styles = {attribute(n, ("styleId",)): n for n in root if local_name(n) == "style"}
    hiding: set[str] = set()
    for name, style in styles.items():
        seen: set[str] = set()
        up = name
        while up in styles and up not in seen and (hides := _hides(styles[up])) is None:
            seen.add(up)
            based = next((n for n in styles[up] if local_name(n) == "basedOn"), None)
            up = "" if based is None else attribute(based, ("val",))
        if up in styles and up not in seen and hides:
            hiding.add(name)
            if attribute(style, ("type",)) == "paragraph" and attribute(style, ("default",)):
                hiding.add("")
    return hiding


def hidden_by_style(parts: Sequence[tuple[str, Any]]) -> Iterator[tuple[str, str]]:
    """The text of a Word file that the style of its table, paragraph or characters hides."""
    styles = dict(parts).get("word/styles.xml")
    hiding = set() if styles is None else _hiding_styles(styles)
    for name, root in parts if hiding else ():
        for paragraph in () if root is None else root.iter("{*}p"):
            table = next((up for up in paragraph.iterancestors() if local_name(up) == "tbl"), ())
            around = {
                _style(paragraph, "pPr", "pStyle"),
                _style(table, "tblPr", "tblStyle") or None,
            }
            said = ""
            for run in paragraph.iter("{*}r"):
                styled = {*around, _style(run, "rPr", "rStyle") or None}
                if _hides(run) is None and not hiding.isdisjoint(styled):
                    said += "".join(run.itertext())
            if said := " ".join(said.split()):
                yield name, said


def _style(node: Any, look: str, style: str) -> str:
    """The style that a table, a paragraph or a run names in its look, or an empty name."""
    looks = next((n for n in node if local_name(n) == look), ())
    named = next((n for n in looks if local_name(n) == style), None)
    return "" if named is None else attribute(named, ("val",))


def readings(root: Any) -> Iterator[str]:
    """What is printed small above Chinese or Japanese characters to say how they are read."""
    for node in root.iter():
        if local_name(node) in ("rPh", "rt") and (said := words_in(node)):
            yield said


def signers(root: Any) -> Iterator[str]:
    """Who made the changes that have no words, such as one of a format."""
    names = (attribute(node, ("author",)) for node in root.iter() if local_name(node) != "comment")
    yield from dict.fromkeys(filter(None, names))


def formula_results(sheet: Any) -> Iterator[str]:
    """What formulas last gave: the reader gives the formula, and a workbook that is not calculated
    again keeps the old result. Of the numbers only those as long as a phone number or an ID."""
    for cell in sheet.iter("{*}c"):
        held = {local_name(n): words_in(n) for n in cell}
        said = held.get("v", "")
        if said and (cell.get("t") == "str" or ("f" in held and re.fullmatch(r"\d{7,}", said))):
            yield said


def links(root: Any) -> Iterator[str]:
    for node in root.iter():
        if local_name(node) == "Relationship" and node.get("TargetMode") == "External":
            yield node.get("Target", "")


def field_codes(root: Any) -> Iterator[str]:
    """What Word's fields hold behind the result they show, such as a file's path or an entry of
    the index, without the fields that only count, date or point into the document."""
    codes, code = [], ""
    for node in root.iter():
        kind = local_name(node)
        if kind == "instrText":
            code += node.text or ""
        elif kind in ("fldChar", "fldSimple"):
            codes += [code, attribute(node, ("instr",))]
            code = ""
    for said in (" ".join(code.split()) for code in [*codes, code]):
        if said and not _PLAIN_FIELD.match(said):
            yield said


# The elements that hold a part of what the dialog has.
_INSIDE = frozenset(
    "listItem listEntry default inputCells dbPr olapPr webPr textPr parameter".split()
)


def from_dialog(node: Any, fields: Sequence[str]) -> Iterator[str]:
    held = [node, *(n for n in node.iter() if local_name(n) in _INSIDE)]
    texts = (attribute(entry, (field,)) for entry in held for field in fields)
    yield from dict.fromkeys(filter(None, texts))
    if local_name(node) in ("dataValidation", "definedName"):
        # A formula that only points to cells says nothing: they are read themselves.
        rules = (words_in(rule) for rule in [*node] or [node])
        yield from (said for said in rules if said and not _REFERENCE.fullmatch(said))
    elif local_name(node) == "cfRule":
        # Most rules only compare cells and small numbers.
        yield from filter(re.compile(r'"|\d{7}').search, map(words_in, node))
