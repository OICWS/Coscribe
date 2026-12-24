"""What a saved file still holds after a request to take something private out of it.

Text goes from the page and stays in the file: in its properties, a comment, a hidden sheet, the
notes, the data behind a chart. Or the file itself says what was taken out. When the request asks
for such a removal, the turn-end note (request_check.py) names where the file holds the words the
request quotes, and lists what it holds where a reader doesn't look, so the model compares that
with what it was asked to remove. Nothing here decides that a word is private, or which of the
quoted words has to go: a sentence can say that in too many ways for a rule to read."""

from __future__ import annotations

import io
import re
import zipfile
from collections import Counter
from collections.abc import Iterator, Sequence
from itertools import groupby
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .removal_office import (
    DIALOGS,
    as_shown,
    attribute,
    field_codes,
    formula_results,
    from_dialog,
    given_names,
    links,
    local_name,
    loose_words,
    other_version,
    paragraphs,
    readings,
    signers,
    words_in,
)
from .removal_pdf import JOINT, LISTED, NEW, READ_TEXT, in_pdf, pdf_pieces, read_elsewhere

REMOVAL = (
    "\n\nThe request speaks of taking something out. If it asks for that, it has to be gone from "
    "the whole file, not only from the page, and the file must not say what was taken out. A "
    "note, a table or a checklist that lists the kinds of private details describes them too: "
    "where the request wants one, word those in general terms, and tell the user the rest in "
    "your reply. It can say that comments, tracked changes or properties were cleaned.\n\nA "
    "sheet, a table or a text that the request says to keep unchanged stays exactly as it is, "
    "also when it holds such words: don't edit it, and tell the user what is still in it. If the "
    "request asks to take nothing out, take nothing out: the places below are then for your "
    "information. They can be incomplete: words in a picture, and in a place that this look "
    "through the file doesn't know, are not in them.{found}"
)
QUOTED = (
    "\n\nWhere the files hold the words that the request quotes. Every place of a word it wants "
    "gone has to be cleaned. A word it wants kept or added, or that only says where to look, is "
    'right where it is. After "stored in" stands every part of the file that has the word, with '
    "how often: look into one that the places before it don't account for:\n{lines}"
)
NAMED = "\n\nPlaces where the files name a kind of detail that the request speaks of:\n{lines}"
UNSEEN = (
    "\n\nWhat the files hold where a reader doesn't look. Take out only what the "
    "request asks to take out:\n{lines}"
)

_LINES = 40
_LINE_CHARS = 200
_HITS = 3
_PACKAGE_BYTES = 50_000_000

_TAKES_OUT = re.compile(
    r"\b(?:remov|delet|strip|suppress|eras|clear|omit|purg)\w*"
    r"|\bclean(?:ed|ing)? (?:up|out|of|the|all|any)\b"
    r"|\b(?:leave|take|taking|cut) out\b|\bget rid of\b"
    r"|(?:\bnot|\bnever|n't) (?:\w+ )?(?:contain|include|show|mention|leave|reveal|expose|appear"
    r"|remain|keep)\w*"
    r"|删(?:除|掉|去)?|去掉|去除|移除|清除|清理|抹去|(?:不要|不能|不得|不可|别)(?:再)?(?:出现|包含|保留|显示|留)",
    re.IGNORECASE,
)
_ALWAYS_PRIVATE = re.compile(
    r"\b(?:redact|anonymi[sz]|de-?identif|saniti[sz]|scrub)\w*|脱敏|匿名|打码|隐去|去标识",
    re.IGNORECASE,
)
_PRIVATE = re.compile(
    r"\b(?:private|personal|confidential|sensitive|internal|secret|metadata|propert(?:y|ies)"
    r"|comments?|tracked|revisions?|pii|names?|phones?|address(?:es)?|e-?mails?|staff|clients?"
    r"|customers?|salar(?:y|ies)|hidden|drafts?|authors?|notes?"
    r"|ssns?|social security|passports?|driver['’]?s licen[cs]es?|national ids?|tax ids?"
    r"|bank|ibans?|(?:account|card|id) (?:numbers?|details?)|identi(?:ty|ties|fiers?)|birth\w*"
    r"|passwords?|credentials?|dobs?|api keys?|signatures?|medical|health|diagnos[ei]s"
    r"|employees?|patients?|students?|contacts?|(?:tele|cell ?|mobile )phones?|tel|mobiles?"
    r"|fax(?:es)?|(?:post|zip) ?codes?|gender|nationalit(?:y|ies)|ethnicity|religions?|marital"
    r"|famil(?:y|ies)|relatives?|people|persons?|individuals?|guests?|attendees?|participants?"
    r"|applicants?|candidates?|suppliers?|vendors?|initials|usernames?|(?:user|login) ?ids?"
    r"|logins?|(?:access )?tokens?|insurance|compensation|wages?|bonus(?:es)?|income|payroll)\b"
    r"|隐私|个人|机密|保密|敏感|内部|元数据|属性|批注|修订|姓名|名字|电话|手机|地址|邮箱|身份证|客户"
    r"|工资|薪|隐藏|草稿|作者|备注|社保|护照|驾照|银行|卡号|账号|账户|出生|生日|密码|密钥|签名|病历"
    r"|病史|员工|患者|病人|学生|联系方式|联系人|传真|邮编|性别|民族|国籍|婚姻|家庭|亲属|年龄"
    r"|人员|供应商|候选人|参会人|用户名|令牌|保险|收入|奖金|报酬",
    re.IGNORECASE,
)
_CLAUSE_END = re.compile(r"[\n;；。]|[.!?！？](?=\s|$)")
# "Do not remove" asks for the opposite, and so does a verb joined to it: "or delete".
_NOT = re.compile(
    r"(?:\b(?:not|never|without|avoid|cannot|(?:instead|rather than|no need) ?(?:of|to)?)|n['’]t"
    r"|不要|不得|不能|不可|不用|不必|不应|不该|无需|无须|请?勿|别|不)"
    r"\s*(?:(?:ever|also|just|simply|yet|accidentally|try to|(?:want|need|have)(?: you)? to"
    r"|under any circumstances|再|随意|直接|擅自)\s*)*$",
    re.IGNORECASE,
)
_OR = re.compile(r"^[\s,/、]*(?:and|和)?\s*$|\b(?:n?or)\s*$|或者?\s*$", re.IGNORECASE)
# From here on, a clause that removes one thing speaks of another it wants in the file.
_TURNS = re.compile(
    r"\b(?:but|keep|except|instead|replace|set|use|add|write|insert|then)\b|但|保留|改为|改成|换成|除了",
    re.IGNORECASE,
)
_QUOTED = re.compile(
    r"`([^`\n]{1,500})`|“([^”\n]{1,500})”|「([^」\n]{1,500})」|\"([^\"\n]{1,500})\""
    r"|‘([^’\n]{1,500})’|『([^』\n]{1,500})』|《([^》\n]{1,500})》|(?<!\w)'([^'\n]{1,500})'(?!\w)"
)

_ITEM_END = re.compile(r"[,，、;:：()（）/]|\b(?:and|or)\b|和|及|与|或", re.IGNORECASE)
_BEFORE_A_KIND = re.compile(
    r"^(?:(?:please|all|any|the|every|each|visible|hidden|remaining|other|of|its|their|our)\s+)+"
    r"|^(?:请|将|把|所有|全部|任何|文件中的|文档中的|里面的)+",
    re.IGNORECASE,
)
_AFTER_A_KIND = re.compile(
    r"\s(?:from|in|on|of|before|for|that|which|so|when|must|should|shall|needs?|ha(?:s|ve)|is|are)\b"
    r"|(?:必须|应该?|需要?|都|全部)$",
    re.IGNORECASE,
)

# Saying that these were cleaned gives nothing away.
_TECHNICAL = re.compile(
    r"\b(?:comment|track|change|revision|metadata|propert|xml|relationship)|批注|修订|元数据|属性",
    re.IGNORECASE,
)

_HEAD = re.compile(r"\[(?:sheet\] (.+) \(|((?:slide|page) \d+)\])")

# Facts a program writes about the file's size and itself.
_PLAIN_PROPERTIES = frozenset(
    "TotalTime Pages Words Characters CharactersWithSpaces Lines Paragraphs Application AppVersion "
    "Template DocSecurity ScaleCrop LinksUpToDate SharedDoc HyperlinksChanged HeadingPairs "
    "TitlesOfParts Slides Notes HiddenSlides MMClips PresentationFormat created modified revision "
    "lastPrinted".split()
)
_BODY = frozenset({"document", "hdr", "ftr", "footnotes", "endnotes", "worksheet", "sst", "sld"})
_PROPERTIES = frozenset({"coreProperties", "Properties"})
# The parts whose text the request check reads or that repeat it, such as the sheets' names.
_READ = _BODY | {"workbook", "Properties"}
_PRINTED = frozenset(
    f"{pages}{edge}" for pages in ("odd", "even", "first") for edge in ("Header", "Footer")
)
# Excel's codes in a printed header: the side, a font, a color, a size, the page number.
_CODE = re.compile(r'&(?:&|"[^"]*"|K(?:[0-9A-Fa-f]{6}|\d\d[+-]\d{3})|\d+|[A-Za-z])')
_ADDRESS = re.compile(r"\b(?:https?|ftp|file)://|\bmailto:", re.IGNORECASE)
# What a reader doesn't see inside a word, such as a soft hyphen, and what stands between two.
_INSIDE = f"[{JOINT}\u00ad\u200b-\u200d\u2060\ufeff]"
_GAP = r"[\s_\u2010-\u2015-]"
_HOLDERS = frozenset({"p", "si", "is", "comment", "text", "rPh", "rt"})
_CONTROL = re.compile(r"[\x00-\x1f\ufffe\uffff\ud800-\udfff]")
_NUMBER = re.compile(r"[-+\d.,%eE\s]+")
_WHO = ("name", "displayName", "author")
_SIGNED = ("comment", "tracked change")


def _clauses(request: str) -> Iterator[str]:
    """From each clause that asks for such a removal, the parts that name what goes."""
    # A full stop or a word such as "keep" inside a quotation ends nothing.
    bare = _QUOTED.sub(lambda quote: "_" * len(quote[0]), request)
    start = 0
    for end in [*(m.start() for m in _CLAUSE_END.finditer(bare)), len(bare)]:
        clause, said = bare[start:end], request[start:end]
        start = end
        verbs = [*_ALWAYS_PRIVATE.finditer(clause)]
        if _PRIVATE.search(said):
            verbs += _TAKES_OUT.finditer(clause)
        yield from _going(clause, said, sorted(verbs, key=lambda verb: verb.start()))


def _going(clause: str, said: str, verbs: list[re.Match[str]]) -> Iterator[str]:
    """What stands before each verb and after it, up to the next one or to what stays."""
    before, kept = 0, False
    for number, verb in enumerate(verbs):
        lead = clause[before : verb.start()]
        turn = max((m.end() for m in _TURNS.finditer(lead)), default=0)
        about = said[before + turn : verb.start()]
        kept = bool(_NOT.search(lead)) or (kept and bool(_OR.search(lead)))
        before = verb.end()
        if kept:
            continue
        end = verbs[number + 1].start() if number + 1 < len(verbs) else len(clause)
        stays = _TURNS.search(clause, verb.end(), end)
        yield about
        yield said[verb.end() : stays.start() if stays else end]


def _quoted(text: str) -> list[str]:
    said = ("".join(groups).strip() for groups in _QUOTED.findall(text))
    return [word for word in said if re.sub(f"{_GAP}|{_INSIDE}", "", word)]


def _kinds(clause: str) -> Iterator[str]:
    """What the clause calls the things that go, such as "home addresses"."""
    for item in _ITEM_END.split(_QUOTED.sub(" ", clause)):
        words = " ".join(_AFTER_A_KIND.split(item, maxsplit=1)[0].split())
        words = _BEFORE_A_KIND.sub("", words)
        if _TECHNICAL.search(words):
            continue
        # One word ("notes") stands in too many files for another reason.
        if (
            2 <= len(re.split(r"[\s-]+", words)) <= 4
            or 4 <= len(words) <= 8
            and words[0] > "\u2e80"
        ):
            yield words


def asks_for_removal(request: str) -> bool:
    return any(True for _ in _clauses(request))


def _parts(data: bytes, inside: str = "") -> Iterator[tuple[str, Any]]:
    """Every part of an Office file and of the Office files in it: its root, or None for one that
    is not XML."""
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        if sum(part.file_size for part in package.infolist()) > _PACKAGE_BYTES:
            raise ValueError("too large to scan")
        for part in package.infolist():
            name = inside + part.filename
            if part.filename.endswith((".xml", ".rels", ".vml")):
                try:
                    yield name, _decoded(etree.fromstring(package.read(part), parser))
                except etree.XMLSyntaxError:
                    yield name, None
            elif not inside and zipfile.is_zipfile(io.BytesIO(held := package.read(part))):
                yield name, None
                yield from _parts(held, name + " > ")
            elif not part.is_dir():
                yield name, None


def _decoded(root: Any) -> Any:
    """`root`, with the characters that Excel writes as codes such as `_x0048_`. A formula and the
    other programs' files have no such codes."""
    from coscribe_xlsx import shown_text

    if "spreadsheetml" in root.tag or local_name(root) in _PROPERTIES:
        for node in root.iter():
            if "_x" in (node.text or "") and local_name(node) != "f":
                node.text = _CONTROL.sub(" ", shown_text(node.text))
            for key, value in node.items():
                if "_x" in value:
                    node.set(key, _CONTROL.sub(" ", shown_text(value)))
    return root


def _in_part(name: str, root: Any) -> Iterator[str]:
    """What one part holds that no page, sheet or slide shows."""
    kind = local_name(root)
    if kind in _PROPERTIES:
        for node in root:
            if local_name(node) not in _PLAIN_PROPERTIES and (said := words_in(node)):
                yield f"[property] {attribute(node, ('name',)) or local_name(node)}: {said}"
        return
    if kind == "sst" and " > " in name:
        yield f"[text in {name.partition(' > ')[0]}] {' | '.join(map(words_in, root))}"
    elif kind == "pivotCacheRecords":
        yield f"[pivot table copy of its source data] {len(root)} rows in {name}"
    elif kind == "externalLink":
        sheets = [attribute(n, ("val",)) for n in root.iter() if local_name(n) == "sheetName"]
        yield f"[saved values of another workbook] {', '.join(sheets)} in {name}"
    elif kind == "notes" or (kind == "sld" and root.get("show") in ("0", "false")):
        said = " / ".join(filter(None, (words_in(n) for n in root.iter() if local_name(n) == "p")))
        if said:
            yield f"[{'notes' if kind == 'notes' else 'hidden slide'}] {said}"
    elif name.startswith("customXml/item") and (said := words_in(root)):
        yield f"[custom data] {said}"
    for node in root.iter():
        if line := _out_of_sight(node, kind in _BODY):
            yield line


def _by_part(hidden: Sequence[tuple[str, str]]) -> dict[str, list[str]]:
    by_part: dict[str, list[str]] = {}
    for part, line in hidden:
        by_part.setdefault(part, []).append(line)
    return by_part


def _not_shown(
    text: Sequence[str], hidden: Sequence[tuple[str, str]], parts: Sequence[tuple[str, Any]]
) -> Iterator[tuple[str, str]]:
    """The texts of the parts that the reader does not open, such as a drawing on a sheet, a chart
    or a layout. That a page says the same words tells nobody that they stand here too."""
    # The reader opens a chart on a slide, and a chart shows most of the workbook behind it.
    shown, page = _Told(text), _plain("\n".join(text))
    labelled = [line for line in text if line.startswith("[") and not line.startswith("[page ")]
    by_part = _by_part(hidden)
    for name, root in parts:
        own = by_part.get(name, [])
        told = [_Told(own if name else [*labelled, *own])]
        if name.startswith("ppt/charts/") or " > " in name:
            told.append(shown)
        if local_name(root) == "worksheet" and (results := dict.fromkeys(formula_results(root))):
            yield name, f"[saved results of formulas in {name}] {' | '.join(results)}"
        if root is None:
            continue
        if not hasattr(root, "iter"):
            unread: dict[str, dict[str, None]] = {}
            for key, words in read_elsewhere(root):
                if not _in_any(words, told):
                    line = " ".join(words.replace(JOINT, "").split())
                    unread.setdefault(key, {})[line] = None
            yield from ((name, f"[text under {key}] {' | '.join(s)}") for key, s in unread.items())
            continue
        # A table repeats the words that head its columns.
        seen = [*told, shown] if name.startswith("xl/tables/") else told
        said = {words: None for words in loose_words(root) if not _in_any(words, seen)}
        read = local_name(root) in _BODY and " > " not in name
        if read:
            said |= dict.fromkeys(_unread(root, [*told, shown], page))
        for words in () if read else filter(None, map(_said_by, root.iter())):
            plain = " > " not in name and _is_amount(words)
            if not plain and not _in_any(words, told):
                said[words] = None
        if said:
            yield name, f"[text in {name}] {' | '.join(said)}"


def _unread(root: Any, told: Sequence[_Told], page: str) -> Iterator[str]:
    """The paragraphs of a page or slide that the reader left out, and what is kept for older
    programs where it says something else than the version that is shown."""
    versions: dict[Any, _Told] = {}
    for paragraph, texts in paragraphs(root):
        words = " ".join("".join(texts).split())
        if not words or _is_amount(words):
            continue
        if (shown := other_version(paragraph)) is not None:
            if shown not in versions:
                versions[shown] = _Told(["".join(held) for _, held in paragraphs(shown)])
            if not versions[shown].has(_spaced(words)):
                yield words
        # The reader can put a mark or a line's end between two pieces of a paragraph.
        elif not _in_any(words, told) and not (len(texts) > 1 and _plain(words) in page):
            yield words


def _said_by(node: Any) -> str:
    """The text of a paragraph, or one that a chart, a pivot table or a link to another workbook
    saved from its source."""
    kind = local_name(node)
    if kind == "p":
        return "" if _is_prompt(node) else words_in(node)
    if kind in ("v", "f"):
        up = node.getparent()
        kept = local_name(up) in ("pt", "cell") or (
            local_name(up) == "c" and (kind == "f" or up.get("t") != "s")
        )
        return words_in(node) if kept else ""
    return node.get("v", "") if kind in ("s", "n") else ""


def _is_amount(words: str) -> bool:
    """Whether this is a number that is no phone number or ID, which has seven digits or more and
    neither a fraction nor commas."""
    long = len(re.sub(r"\D", "", words)) >= 7 and not re.search(r"^[^.]*\.[^.]*$|[,eE%]", words)
    return bool(_NUMBER.fullmatch(words)) and not long


def _is_prompt(node: Any) -> bool:
    """Whether a text only tells what to type into an empty place of a layout. The words in a
    layout's header and footer are printed as they are."""
    shape = next((up for up in node.iterancestors() if local_name(up) == "sp"), None)
    # Looking only where the place is named keeps a shape of many paragraphs fast.
    about = (inner for part in ([] if shape is None else shape[:1]) for inner in part)
    places = (
        n for inner in about if local_name(inner) == "nvPr" for n in inner if local_name(n) == "ph"
    )
    return any(place.get("type") not in ("ftr", "hdr") for place in places)


def _out_of_sight(node: Any, in_body: bool) -> str:
    kind, said = local_name(node), ""
    if kind in ("comment", "cm", "threadedComment"):
        kind, said = "comment", words_in(node)
    elif kind in ("author", "cmAuthor", "person"):
        names = [attribute(node, _WHO) or words_in(node), attribute(node, ("userId",))]
        return f"[name kept with the comments] {' | '.join(dict.fromkeys(filter(None, names)))}"
    elif kind == "docVar":
        return f"[document variable] {' '.join(node.values())}"
    elif kind in ("docPr", "cNvPr"):
        texts = (attribute(node, (name,)) for name in ("title", "descr"))
        kind, said = "picture description", " | ".join(dict.fromkeys(filter(None, texts)))
    elif kind in DIALOGS and not (kind == "tag" and node.get("name")):
        # PowerPoint's add-ins number every shape with tags that have a name.
        kind, said = DIALOGS[kind][0], " | ".join(from_dialog(node, DIALOGS[kind][1]))
    elif in_body and kind in ("del", "ins", "moveFrom", "moveTo"):
        kind, said = "tracked change", words_in(node)
    elif kind in _PRINTED:
        kind, said = "printed header or footer", _printed(node.text or "", " ").strip()
    elif kind == "vanish" and attribute(node, ("val",)) not in ("0", "false", "off"):
        run = node.getparent().getparent()
        kind, said = "hidden text", words_in(run) if local_name(run) == "r" else ""
    if not said:
        return ""
    who = attribute(node, _WHO)
    return f"[{kind}{' by ' + who if who and kind in _SIGNED else ''}] {said}"


def _printed(text: str, mark: str) -> str:
    return _CODE.sub(lambda code: "&" if code[0] == "&&" else mark, text)


def _in_workbook(path: Path) -> Iterator[str]:
    from coscribe_xlsx import open_workbook, value_text

    def shown(cells: Any) -> str:
        return " | ".join(value_text(cell.value) for cell in cells)

    for sheet in open_workbook(path).worksheets:
        # Going through a range makes every empty cell in it, of which there can be millions.
        by_row: dict[int, list[Any]] = {}
        by_column: dict[int, list[Any]] = {}
        for (row, column), cell in sorted(sheet._cells.items()):
            if cell.value is not None:
                by_row.setdefault(row, []).append(cell)
                by_column.setdefault(column, []).append(cell)
        if sheet.sheet_state != "visible":
            rows = (line for cells in by_row.values() if (line := shown(cells)))
            yield f"[hidden sheet] {sheet.title}: {' / '.join(_first(rows))}"
            continue
        for number, look in sheet.row_dimensions.items():
            if look.hidden and (line := shown(by_row.get(number, ()))):
                yield f"[hidden row] {sheet.title}!{number}: {line}"
        for look in sheet.column_dimensions.values():
            if look.hidden and look.min and look.max:
                for cells in (by_column[n] for n in sorted(by_column) if look.min <= n <= look.max):
                    if line := shown(cells):
                        yield f"[hidden column] {sheet.title}!{cells[0].column_letter}: {line}"


def _unused_texts(parts: Sequence[tuple[str, Any]]) -> Iterator[tuple[str, str]]:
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


def _first(lines: Iterator[str], count: int = 5) -> list[str]:
    return [line for _, line in zip(range(count), lines, strict=False)]


def _spelled(word: str) -> str:
    said = ""
    for before, letter in zip(" " + word, word, strict=False):
        # A line can end inside a word that has no spaces.
        inside = _INSIDE if min(before, letter) < "\u2e80" else rf"[\s{_INSIDE[1:]}"
        said += f"{inside}*" if said else ""
        said += "['\u2019]" if letter in "'\u2019" else re.escape(letter)
    return said


def _holds(word: str, plural: bool = False) -> re.Pattern[str]:
    if plural:
        word = re.sub(r"(?<=ss)es$|(?<=[^\Ws])s$", "", word)
    parts = [part for part in re.split(f"{_GAP}+", re.sub(_INSIDE, "", word)) if part]
    said = f"{_GAP}+".join(map(_spelled, parts)) + "(?:es|s)?" * plural
    # "Draft" is not in "drafting"; Chinese puts no spaces around a word.
    first, last = (
        (r"(?<![^\W_])" if word[0] < "\u2e80" else ""),
        (r"(?![^\W_])" if word[-1] < "\u2e80" else ""),
    )
    return re.compile(first + said + last, re.IGNORECASE)


def _around(where: str, line: str, at: int) -> str:
    start = max(0, at - 60)
    said = ("..." if start else "") + " ".join(line[start : at + 100].replace(JOINT, "").split())
    return f'{where}: "{said}"' if where else f'"{said}"'


def _paged(text: Sequence[str]) -> list[str]:
    """The lines of a PDF's page as one, since a line can end inside a name."""
    lines: list[str] = []
    head = ""
    for line in text:
        if _HEAD.match(line):
            head = line
        elif head and lines[-1] != head:
            lines[-1] += "\n" + line
            continue
        lines.append(line)
    return lines


def _hits(word: re.Pattern[str], text: Sequence[str]) -> list[str]:
    """The lines with the word, each with its sheet, slide or page. The first of every one comes
    before a second of the same, so that a sheet that keeps the word hides no other."""
    where, first, more = "", {}, []
    for line in text:
        if head := _HEAD.match(line):
            where = head[1] or head[2]
        for hit in word.finditer(line):
            said = _around("" if head else where, line, hit.start())
            if where in first:
                more.append(said)
            else:
                first[where] = said
    return [*first.values(), *more]


def _holder(node: Any) -> Any:
    """The paragraph or cell a piece of text belongs to: a word can be split over its runs. A
    reading printed above the characters is a text of its own."""
    return next((up for up in node.iterancestors() if local_name(up) in _HOLDERS), node)


def _is_free(root: Any) -> bool:
    """Whether a part is custom data or a drawing of the old kind, whose elements follow no rule
    that says where one text ends and the next begins."""
    return not re.search(r"^\{[^}]*(?:openxmlformats|microsoft|oclc)", str(root.tag))


def _pieces(root: Any, listed: str, free: bool) -> Iterator[tuple[str, str, str]]:
    """Every text and attribute of a part: where it stands, what it says, and whether it is
    new, already in the list of what is out of sight, or of the kind that the reader gives.
    `listed` is that list for a part that is in it word for word, `free` a part whose texts are
    looked through as one."""
    if not hasattr(root, "iter"):
        yield from pdf_pieces(root)
        return
    runs: dict[tuple[Any, str], list[str]] = {}
    if free:
        texts = [text for text in root.itertext() if text]
        yield "", JOINT.join(texts), LISTED if all(text in listed for text in texts) else NEW
    for node in root.iter():
        kind = local_name(node)
        line = _out_of_sight(node, local_name(root) in _BODY)
        for key, value in node.items():
            value = as_shown(value, JOINT) if key == "formatCode" else value
            yield "", value, LISTED if value in line else READ_TEXT if kind == "sheet" else NEW
        if free and isinstance(node.tag, str):
            continue
        if kind in ("t", "delText", "instrText"):
            runs.setdefault((_holder(node), kind), []).append(node.text or "")
        elif kind in ("tab", "br", "cr", "noBreakHyphen"):
            runs.setdefault((_holder(node), "t"), []).append(" ")
        elif not len(node) and node.text:
            up = node.getparent()
            parent = local_name(up) if up is not None else ""
            # The reader gives a cell's formula, not the result that is stored beside it.
            result = kind == "v" and up is not None and any(local_name(n) == "f" for n in up)
            shown = kind in ("v", "f") and parent == "c" and not result or kind == "lpstr"
            # A program's own labels for its counts, such as "Slide Titles", say nothing.
            label = kind == "lpstr" and parent == "variant"
            told = LISTED if line or label or node.text in listed else NEW
            said = _printed(node.text, JOINT) if kind in _PRINTED else node.text
            said = as_shown(said, JOINT) if kind == "formatCode" else said
            yield "", said, READ_TEXT if shown and not label else told
    for run in runs.values():
        yield "", JOINT.join(run), READ_TEXT


def _plain(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).casefold()


def _spaced(text: str) -> str:
    """The words between spaces, so that a name such as "Li" is not found in "client"."""
    words = re.sub(r"[\W_]+", " ", text.replace(JOINT, "")).strip().casefold()
    return f" {words} " if words else ""


class _Told:
    """Texts in which thousands of others are looked up: whether three words stand together
    anywhere is known without going through all of it."""

    def __init__(self, texts: Sequence[str]) -> None:
        self._text = _spaced("\n".join(texts))
        self._whole = {_spaced(text) for text in texts}
        self._runs: dict[int, set[tuple[str, ...]]] = {}

    def has(self, spaced: str) -> bool:
        words = spaced.split()
        if spaced in self._whole:
            return True
        length = min(len(words), 3)
        if length not in self._runs:
            told = self._text.split()
            self._runs[length] = set(zip(*(told[n:] for n in range(length)), strict=False))
        first = tuple(words[:length])
        return (
            not words or first in self._runs[length] and (len(words) <= 3 or spaced in self._text)
        )


def _in_any(words: str, told: Sequence[_Told]) -> bool:
    spaced = _spaced(words)
    return any(texts.has(spaced) for texts in told)


class _Rest:
    """A part's texts beside what the page's text and the list of what is out of sight have."""

    def __init__(self, name: str, root: Any, own: list[str], read: str) -> None:
        custom = "customXml/" in name
        listed = local_name(root) in _PROPERTIES or custom
        free = hasattr(root, "iter") and (custom or _is_free(root))
        self._name = name
        pieces = _pieces(root, "\n".join(own) if listed else "", free)
        self._pieces = list(pieces)
        self._told = (_plain("\n".join(own)), read)

    def places(self, word: re.Pattern[str]) -> tuple[list[str], list[tuple[str, int]]]:
        """The first place in this part that was not told yet, and the part with its count. The
        count is always given: that the same words were read somewhere can't prove that it was
        this place, and one that may keep the word must not hide another."""
        new: dict[str, str] = {}
        count: Counter[str] = Counter()
        for where, piece, told in self._pieces:
            # A link writes the spaces of a file's name as codes.
            link = self._name.endswith(".rels") or where == "PDF /URI" or _ADDRESS.search(piece)
            if link and not word.search(piece):
                piece = unquote(piece)
            for hit in word.finditer(piece):
                count[where] += 1
                if told == LISTED or (told == READ_TEXT and self._is_told(piece, hit)):
                    continue
                if where not in new:
                    new[where] = _around(self._name or where, piece, hit.start())
        return list(new.values()), [(self._name or key, n) for key, n in count.items()]

    def _is_told(self, piece: str, hit: re.Match[str]) -> bool:
        # The reader puts marks of its own between the words, so only the nearest count.
        near = _plain(piece[max(0, hit.start() - 12) : hit.end() + 12])
        return any(near in told for told in self._told)


def _rest(
    text: Sequence[str], hidden: Sequence[tuple[str, str]], parts: Sequence[tuple[str, Any]]
) -> list[_Rest]:
    # What was not read may hold the word beside a place that was.
    partly = any(line.startswith("[") and "not read" in line for line in text)
    lines = [*([] if partly else text), *(line for part, line in hidden if not part)]
    read = _plain("\n".join(lines))
    rest, by_part = [], _by_part(hidden)
    for name, root in parts:
        if root is not None:
            shows = not name or (" > " not in name and local_name(root) in _READ)
            rest.append(_Rest(name, root, by_part.get(name, []), read if shows else ""))
    return rest


def left_behind(
    request: str, files: Sequence[tuple[str, Path, Sequence[str] | None]]
) -> str | None:
    """The part of the turn-end note on a removal: `files` are the saved ones, each with its name
    and the text the note's reader found in it, or None for one it could not read. The answer is
    None when the request asks for no removal or the files hold nothing to look at."""
    clauses = list(_clauses(request))
    if not clauses:
        return None
    words = list(dict.fromkeys(word for said in (*clauses, request) for word in _quoted(said)))
    kinds = list(dict.fromkeys(kind.lower() for clause in clauses for kind in _kinds(clause)))
    still: list[str] = []
    named: list[str] = []
    unseen: list[str] = []
    for name, path, lines_read in files:
        if lines_read is None:
            unseen.append(f"{name} could not be read, so nobody looked for what is left in it")
            continue
        text = _paged(lines_read) if path.suffix.lower() == ".pdf" else lines_read
        try:
            hidden, parts = _scan(path)
            rest = _rest(text, hidden, parts) if words else []
        except Exception as error:
            unseen.append(f"{name} could not be scanned ({type(error).__name__})")
            continue
        for word in words:
            if places := _places(_holds(word), text, hidden, rest):
                still.append(f'"{word}" in {name}: {"; ".join(places)}')
        hidden += _not_shown(text, hidden, parts)
        for kind in kinds:
            if places := _places(_holds(kind, plural=True), text, hidden, ()):
                named.append(f'"{kind}" in {name}: {"; ".join(places)}')
        lines = dict.fromkeys(
            line[:_LINE_CHARS] + "..." * (len(line) > _LINE_CHARS) for _, line in hidden
        )
        # First, so that no long list pushes out where nobody has looked yet.
        skipped = [line for line in lines_read if line.startswith("[not read: ")]
        lines = dict.fromkeys(skipped) | lines
        most = max(_LINES // len(files), 5)
        unseen += [f"{name}: {line}" for line in [*lines][:most]]
        if len(lines) > most:
            unseen.append(f"{name}: ... {len(lines) - most} more")
    found = QUOTED.format(lines=_listed(still, len(still))) if still else ""
    found += NAMED.format(lines=_listed(named)) if named else ""
    found += UNSEEN.format(lines=_listed(unseen, len(unseen))) if unseen else ""
    return REMOVAL.format(found=found) if found else None


def _listed(lines: list[str], most: int = _LINES) -> str:
    more = [f"- ... {len(lines) - most} more"] if len(lines) > most else []
    return "\n".join([*(f"- {line}" for line in lines[:most]), *more])


def _scan(path: Path) -> tuple[list[tuple[str, str]], list[tuple[str, Any]]]:
    """What the file holds out of sight, each line with its part, and all its parts, of which a PDF
    is one."""
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        return [("", line) for line in in_pdf(reader)], [("", reader)]
    parts = list(_parts(path.read_bytes()))
    hidden = [(n, line) for n, root in parts if root is not None for line in _in_part(n, root)]
    if path.suffix.lower() == ".xlsx":
        hidden += [("", line) for line in _in_workbook(path)]
        hidden += _unused_texts(parts)
    # A file can have so many links that they come last, after what is rarer.
    for name, root in parts:
        if root is not None:
            hidden += [(name, f"[link] {to}") for to in links(root)]
            hidden += [(name, f"[field code] {code}") for code in field_codes(root)]
    for name, root in parts:
        if root is not None and local_name(root) in _BODY:
            hidden += [(name, f"[name kept with the tracked changes] {w}") for w in signers(root)]
        if root is not None and (given := dict.fromkeys(given_names(root))):
            hidden.append(
                (name, f"[names of bookmarks, cells or protected ranges] {' | '.join(given)}")
            )
        if root is not None and (above := dict.fromkeys(readings(root))):
            hidden.append((name, f"[readings above characters] {' | '.join(above)}"))
    opened = {name.partition(" > ")[0] for name, _ in parts if " > " in name}
    for name, root in parts:
        if root is None and name not in opened and "/media/" not in name:
            hidden.append((name, f"[file inside, not read] {name}"))
    return hidden, parts


def _places(
    word: re.Pattern[str],
    text: Sequence[str],
    hidden: Sequence[tuple[str, str]],
    rest: Sequence[_Rest],
) -> list[str]:
    seen = _hits(word, text)
    out_of_sight = _hits(word, [line for _, line in hidden])
    places = [*seen[:_HITS], *out_of_sight[:_HITS]]
    if (more := len(seen) + len(out_of_sight) - len(places)) > 0:
        places.append(f"{more} more")
    stored: list[tuple[str, int]] = []
    for part in rest:
        new, held = part.places(word)
        places += new
        stored += held
    return [*places, f"stored in {', '.join(_ranges(stored))}"] if stored else places


def _ranges(stored: Sequence[tuple[str, int]]) -> list[str]:
    """Every part with its count. Numbered ones in a row are one entry, so that a word in each of
    300 slides needs no limit that would leave a part out."""
    numbers: dict[tuple[str, str, int], list[int]] = {}
    for name, count in stored:
        match = re.fullmatch(r"(.*?[^\d])([1-9]\d*)(\.\w+)", name)
        before, number, after = match.groups() if match else (name, "0", "")
        numbers.setdefault((before, after, count), []).append(int(number))
    said = []
    for (before, after, count), found in numbers.items():
        found.sort()
        for _, row in groupby(enumerate(found), lambda pair: pair[1] - pair[0]):
            first, *more = [number for _, number in row]
            name = f"{before}{first or ''}{f' to {more[-1]}' if more else ''}{after}"
            said.append(f"{name} ({count}{' each' if more else ''})")
    return said
