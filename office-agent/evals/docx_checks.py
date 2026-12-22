"""Deterministic checks of a produced Word document.

Everything is read from the file's XML rather than through python-docx's `paragraph.text`,
which leaves out text inside a tracked insertion. A document is read in two views: *accepted*
(every tracked change applied: what a reader sees after "Accept all") and *rejected* (every
change undone: what "Reject all" gives back, which must equal the input for a redline).
"""

from __future__ import annotations

import re
import zipfile
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lxml import etree

from .pptx_checks import check_page_count
from .preservation import preservation
from .render import render_pages
from .tasks import DocxExpect, Task, revision_decisions
from .text_checks import check_facts, contains, find_inventions, normalise

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {
    "w": W,
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}
_EMU_PER_TWIP = 635
_DEFAULT_TEXT_WIDTH_TWIPS = 12240 - 2 * 1440
_FIT_TOLERANCE = 1.01


_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"


def _q(tag: str) -> str:
    return f"{{{W}}}{tag}"


@dataclass
class Paragraph:
    style: str
    accepted: str
    rejected: str
    has_image: bool
    in_table: bool
    look: str = ""


@dataclass
class Document:
    paragraphs: list[Paragraph]
    tables: list[dict[str, Any]]
    styles: set[str]
    headers: list[str]
    footers: list[str]
    inserted: int
    deleted: int
    has_toc: bool
    image_widths: list[int]
    text_width: int
    xml: dict[str, etree._Element] = field(default_factory=dict, repr=False)

    def accepted_text(self) -> str:
        return "\n".join(p.accepted for p in self.paragraphs)

    def rejected_text(self) -> str:
        return "\n".join(p.rejected for p in self.paragraphs)


def _inside(node: Any, tag: str, namespace: str = W) -> bool:
    return any(a.tag == f"{{{namespace}}}{tag}" for a in node.iterancestors())


def _text(paragraph: Any, view: str) -> str:
    parts = []
    for node in paragraph.iter(_q("t"), _q("delText"), _q("tab"), _q("br")):
        # A tab stop defined in the paragraph's properties is not a tab the reader sees.
        if _inside(node, "pPr") or (
            node.tag in (_q("tab"), _q("br")) and node.getparent().tag != _q("r")
        ):
            continue
        if node.tag == _q("delText"):
            keep = view == "rejected"
        else:
            keep = not (_inside(node, "del") if view == "accepted" else _inside(node, "ins"))
        if keep:
            is_text = node.tag in (_q("t"), _q("delText"))
            parts.append((node.text or "") if is_text else " ")
    return "".join(parts)


def _style_names(styles_root: Any) -> dict[str, str]:
    names = {}
    for style in styles_root.iter(_q("style")):
        name = style.find(_q("name"))
        if name is not None:
            names[style.get(_q("styleId"))] = name.get(_q("val")).lower()
    return names


def _plain(root: Any) -> str:
    return "\n".join("".join(t.text or "" for t in p.iter(_q("t"))) for p in root.iter(_q("p")))


def _text_width(body: Any) -> int:
    sections = list(body.iter(_q("sectPr")))
    if not sections:
        return _DEFAULT_TEXT_WIDTH_TWIPS
    size, margin = sections[-1].find(_q("pgSz")), sections[-1].find(_q("pgMar"))
    if size is None or margin is None:
        return _DEFAULT_TEXT_WIDTH_TWIPS
    return (
        int(size.get(_q("w"), 12240))
        - int(margin.get(_q("left"), 1440))
        - int(margin.get(_q("right"), 1440))
    )


# Revision ids and change marks say who typed what when, not how it looks; the paragraph mark's
# own run format shows nowhere.
_NOT_LOOK = {_q("pPrChange"), _q("rPrChange"), _q("rPr")}


def _canonical(node: Any) -> str:
    if node is None:
        return ""
    copy = etree.fromstring(etree.tostring(node))
    for element in list(copy.iter()):
        if element is not copy and element.tag in _NOT_LOOK:
            element.getparent().remove(element)
            continue
        for name in [n for n in element.attrib if "rsid" in n]:
            del element.attrib[name]
    # An empty properties element sets nothing: it looks as an absent one does.
    if not len(copy) and not copy.attrib:
        return ""
    return etree.tostring(copy, method="c14n").decode()


def _look(paragraph: Any) -> str:
    """How a paragraph is set: its own properties, then each character's run format, so runs
    split or joined with the same format look the same. Text a tracked change deletes is left
    out, as in the accepted view."""
    parts = [_canonical(paragraph.find(_q("pPr")))]
    for run in paragraph.iter(_q("r")):
        if _inside(run, "del"):
            continue
        r_pr = _canonical(run.find(_q("rPr")))
        parts.extend(r_pr for t in run.iter(_q("t")) for _ in (t.text or ""))
    return "|".join(parts)


def read_document(path: Path) -> Document:
    with zipfile.ZipFile(path) as archive:
        body = etree.fromstring(archive.read("word/document.xml"))
        has_styles = "word/styles.xml" in archive.namelist()
        names = (
            _style_names(etree.fromstring(archive.read("word/styles.xml"))) if has_styles else {}
        )
        stories = {
            name: etree.fromstring(archive.read(name))
            for name in sorted(archive.namelist())
            if re.fullmatch(r"word/(header\d*|footer\d*|footnotes|endnotes|comments)\.xml", name)
        }
        headers = [_plain(r) for name, r in stories.items() if name.startswith("word/header")]
        footers = [_plain(r) for name, r in stories.items() if name.startswith("word/footer")]
    paragraphs = []
    for node in body.iter(_q("p")):
        if _inside(node, "Fallback", _MC):
            continue
        style_node = node.find("w:pPr/w:pStyle", NS)
        style_id = style_node.get(_q("val")) if style_node is not None else None
        paragraphs.append(
            Paragraph(
                style=names.get(style_id, "normal") if style_id else "normal",
                accepted=_text(node, "accepted"),
                rejected=_text(node, "rejected"),
                has_image=node.find(".//w:drawing", NS) is not None,
                in_table=_inside(node, "tbl"),
                look=_look(node),
            )
        )
    tables = []
    for table in body.iter(_q("tbl")):
        if _inside(table, "tbl"):
            continue
        rows = table.findall(_q("tr"))
        cells = [[_text(c, "accepted").strip() for c in r.findall(_q("tc"))] for r in rows]
        tables.append(
            {"rows": len(rows), "cols": max((len(r) for r in cells), default=0), "cells": cells}
        )
    instructions = [t.text or "" for t in body.iter(_q("instrText"))]
    instructions += [f.get(_q("instr")) or "" for f in body.iter(_q("fldSimple"))]
    gallery = [g.get(_q("val")) or "" for g in body.iter(_q("docPartGallery"))]
    return Document(
        paragraphs=paragraphs,
        tables=tables,
        styles=set(names.values()),
        headers=headers,
        footers=footers,
        inserted=sum(1 for n in body.iter(_q("ins")) if n.getparent().tag != _q("rPr")),
        deleted=sum(1 for n in body.iter(_q("del")) if n.getparent().tag != _q("rPr")),
        has_toc=any(re.match(r"\s*TOC\b", i) for i in instructions)
        or any("table of contents" in g.lower() for g in gallery),
        image_widths=[int(e.get("cx", 0)) for e in body.iterfind(".//w:drawing//wp:extent", NS)],
        text_width=_text_width(body),
        xml={"word/document.xml": body, **stories},
    )


def check_opens(path: Path) -> dict[str, Any]:
    try:
        document = read_document(path)
    except Exception as exc:  # noqa: BLE001 -- a file that cannot be read is the finding
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    return {"ok": True, "paragraphs": len(document.paragraphs)}


_HEADING = re.compile(r"heading (\d)")


def heading_level(style: str) -> int | None:
    if style == "title":
        return 0
    found = _HEADING.fullmatch(style)
    return int(found.group(1)) if found else None


def headings_of(document: Document) -> list[tuple[int, str]]:
    found = []
    for paragraph in document.paragraphs:
        level = heading_level(paragraph.style)
        if level is not None and paragraph.accepted.strip():
            found.append((level, paragraph.accepted.strip()))
    return found


def check_headings(document: Document, wanted: list[dict[str, Any]]) -> dict[str, Any]:
    """The wanted headings, in order, among the document's own heading paragraphs: bold text in
    a Normal paragraph is not a heading a reader can navigate by."""
    have = headings_of(document)
    position, missing = 0, []
    for spec in wanted:
        for index in range(position, len(have)):
            level, text = have[index]
            wanted_level = spec.get("level")
            levels = wanted_level if isinstance(wanted_level, list) else [wanted_level]
            if level == 0 and 0 not in levels:
                continue
            if contains(text, spec["text"]) and (wanted_level is None or level in levels):
                position = index + 1
                break
        else:
            missing.append(spec["text"])
    return {
        "ok": not missing,
        "missing_or_out_of_order": missing,
        "found": [f"{'#' * max(level, 1)} {text}" for level, text in have],
    }


def check_toc(document: Document) -> dict[str, Any]:
    return {"ok": document.has_toc}


def check_tables(document: Document, wanted: list[dict[str, Any]]) -> dict[str, Any]:
    """Each wanted table is a different real table of the document, big enough and, when asked,
    with these words in its first row."""
    free = list(range(len(document.tables)))
    missing = []
    for spec in wanted:
        for index in free:
            table = document.tables[index]
            header = " ".join(table["cells"][0]) if table["cells"] else ""
            if (
                table["rows"] >= spec["rows_min"]
                and table["cols"] >= spec["cols_min"]
                and all(contains(header, word) for word in spec.get("header", []))
            ):
                free.remove(index)
                break
        else:
            missing.append(spec)
    return {
        "ok": not missing,
        "found": [(t["rows"], t["cols"]) for t in document.tables],
        "missing": missing,
    }


def check_images(document: Document, minimum: int, fit: bool) -> dict[str, Any]:
    limit = document.text_width * _EMU_PER_TWIP * _FIT_TOLERANCE
    too_wide = [w for w in document.image_widths if w > limit] if fit else []
    return {
        "ok": len(document.image_widths) >= minimum and not too_wide,
        "count": len(document.image_widths),
        "minimum": minimum,
        "wider_than_text_cm": [round(w / 360_000, 1) for w in too_wide],
    }


def _read_part(path: Path, name: str) -> str:
    with zipfile.ZipFile(path) as package:
        return package.read(name).decode("utf-8")


def check_charts(path: Path, minimum: int, values: list[float]) -> dict[str, Any]:
    """Native charts are in the file and between them draw every number asked for."""
    with zipfile.ZipFile(path) as package:
        parts = [n for n in package.namelist() if re.fullmatch(r"word/charts/chart\d+\.xml", n)]
        drawn: set[float] = set()
        for name in parts:
            root = etree.fromstring(package.read(name))
            for node in root.iter("{http://schemas.openxmlformats.org/drawingml/2006/chart}v"):
                try:
                    drawn.add(float(node.text or ""))
                except ValueError:
                    continue
    missing = [v for v in values if v not in drawn]
    return {"ok": len(parts) >= minimum and not missing, "count": len(parts), "missing": missing}


def check_captions(document: Document, wanted: list[dict[str, Any]]) -> dict[str, Any]:
    missing = []
    for spec in wanted:
        style, start = str(spec["style"]).lower(), normalise(str(spec["starts_with"]))
        for index, paragraph in enumerate(document.paragraphs):
            if paragraph.style != style or not normalise(paragraph.accepted).startswith(start):
                continue
            if spec.get("below_image") and not (index and document.paragraphs[index - 1].has_image):
                continue
            break
        else:
            missing.append(spec)
    return {"ok": not missing, "missing": missing}


_Location = tuple[str, int | None]
_Revision = tuple[_Location, etree._Element]


def _revision_state(
    stories: dict[str, etree._Element],
) -> tuple[dict[str, list[_Revision]], dict[_Location, etree._Element]]:
    from coscribe.tools.office.docx import REVISION_KINDS

    tags = tuple(_q(kind) for kind in REVISION_KINDS)
    changes: dict[str, list[_Revision]] = {}
    paragraphs: dict[_Location, etree._Element] = {}
    for name, root in stories.items():
        positions = {p: (name, i) for i, p in enumerate(root.iter(_q("p")), 1)}
        paragraphs.update({location: p for p, location in positions.items()})
        for node in root.iter(*tags):
            paragraph = next(node.iterancestors(_q("p")), None)
            location = positions.get(paragraph, (name, None))
            ident = node.get(_q("id"), "")
            changes.setdefault(ident, []).append((location, node))
    return changes, paragraphs


def _settle(node: etree._Element, direction: str) -> None:
    if (node.tag == _q("ins")) == (direction == "accept"):
        if node.tag == _q("del"):
            for deleted in node.iter(_q("delText")):
                if next(deleted.iterancestors(_q("del"))) is node:
                    deleted.tag = _q("t")
        for child in list(node):
            node.addprevious(child)
    node.getparent().remove(node)


def _check_decisions(
    document: Document, original: Document, decisions: dict[str, str]
) -> dict[str, Any]:
    # Keep the original index even when settling an outer revision detaches an
    # unnamed child. That child's ID must still be pending in the candidate.
    before, source = _revision_state(deepcopy(original.xml))
    after, candidate = _revision_state(document.xml)
    targets = set()
    selected = []
    for ident, direction in decisions.items():
        if len(before.get(ident, [])) != 1:
            return {"ok": False, "error": f"revision {ident} is missing or ambiguous in original"}
        location, node = before.pop(ident)[0]
        if (
            location not in source
            or node.tag not in (_q("ins"), _q("del"))
            or not any(t.text for t in node.iter(_q("t"), _q("delText")))
        ):
            return {"ok": False, "error": f"revision {ident} is not a text insertion or deletion"}
        targets.add(location)
        selected.append((node, direction))

    # A pending ancestor must contain the result of its child's decision.
    for node, direction in selected:
        _settle(node, direction)

    def pending(changes: list[_Revision]) -> list[tuple[_Location, bytes]]:
        return [(at, etree.tostring(n, method="c14n", exclusive=True)) for at, n in changes]

    changed = sorted(
        ident
        for ident in before.keys() | after.keys()
        if pending(before.get(ident, [])) != pending(after.get(ident, []))
    )
    wrong = [
        f"{name} paragraph {i}"
        for name, i in sorted(targets)
        if (name, i) not in candidate
        or any(
            _text(source[name, i], view) != _text(candidate[name, i], view)
            for view in ("accepted", "rejected")
        )
    ]
    return {"ok": not changed and not wrong, "pending_mismatch": changed, "wrong_text": wrong}


def _targets_restored(document: Document, original: Document, scope: list[str]) -> bool:
    """Rejecting the redline brings every paragraph it was asked to change back, and leaves no
    paragraph more than there was: what still differs is outside the request."""
    got = [normalise(p.rejected) for p in document.paragraphs if p.rejected.strip()]
    before = [p.accepted for p in original.paragraphs if p.accepted.strip()]
    targets = [normalise(text) for text in before if any(token in text for token in scope)]
    return len(got) <= len(before) and all(text in got for text in targets)


def check_tracked(
    document: Document,
    spec: dict[str, Any],
    original: Document | None,
    scope: list[str] | None = None,
) -> dict[str, Any]:
    """Check a new redline or decisions on the original's pending changes."""
    report: dict[str, Any] = {
        "inserted": document.inserted,
        "deleted": document.deleted,
        "ok": document.inserted >= spec.get("min_ins", 0)
        and document.deleted >= spec.get("min_del", 0),
    }
    if spec.get("rejected_equals_original"):
        if original is None:
            return {**report, "ok": False, "error": "the original could not be read"}
        got = normalise(document.rejected_text())
        want = normalise(original.accepted_text())
        report["rejected_equals_original"] = got == want
        # Lets a verdict tell an untracked edit of the target from damage elsewhere.
        report["targets_restored"] = report["ok"] and _targets_restored(
            document, original, scope or []
        )
        report["ok"] = report["ok"] and got == want
    decisions = revision_decisions(spec)
    if decisions:
        if original is None:
            return {**report, "ok": False, "error": "the original could not be read"}
        review = _check_decisions(document, original, decisions)
        report["decisions"] = review
        report["ok"] = report["ok"] and review["ok"]
    return report


def check_unchanged(
    document: Document, original: Document, may_change: list[str]
) -> dict[str, Any]:
    """Every paragraph of the original that the request did not cover is still in the result
    (anywhere: a section may move), with the same words, style and format. A paragraph is covered
    when it holds one of `may_change`. Lists the ones gone and the ones set differently."""
    pool = [p for p in document.paragraphs if p.accepted.strip()]
    missing: list[str] = []
    restyled: list[dict[str, str]] = []
    checked = 0
    for paragraph in original.paragraphs:
        text = paragraph.accepted.strip()
        if not text or any(m in text for m in may_change):
            continue
        checked += 1
        same_text = [p for p in pool if p.accepted.strip() == text]
        exact = next(
            (p for p in same_text if p.style == paragraph.style and p.look == paragraph.look), None
        )
        if exact is not None:
            pool.remove(exact)
        elif same_text:
            pool.remove(same_text[0])
            what = "style" if same_text[0].style != paragraph.style else "format"
            restyled.append({"paragraph": text[:60], "changed": what})
        else:
            missing.append(text[:60])
    return {
        "ok": not missing and not restyled,
        "checked": checked,
        "missing": missing,
        "restyled": restyled,
    }


def check_style_uses(document: Document, wanted: dict[str, int]) -> dict[str, Any]:
    used = [p.style for p in document.paragraphs if p.accepted.strip()]
    problems = [
        f"{name!r} used by {used.count(name.lower())} paragraphs, expected {count}"
        for name, count in wanted.items()
        if used.count(name.lower()) < count
    ]
    return {"ok": not problems, "problems": problems}


def check_template(document: Document, original: Document, expect: DocxExpect) -> dict[str, Any]:
    """The user's file is still the base: its styles are defined, its header and footer text is
    there and the text is set in its styles instead of the defaults."""
    problems = []
    lacking = [s for s in expect.styles if s.lower() not in document.styles]
    if lacking:
        problems.append(f"styles no longer defined: {lacking}")
    header, footer = "\n".join(document.headers), "\n".join(document.footers)
    problems += [f"header lacks {w!r}" for w in expect.header_has if not contains(header, w)]
    problems += [f"footer lacks {w!r}" for w in expect.footer_has if not contains(footer, w)]
    problems += check_style_uses(document, expect.style_uses)["problems"]
    used = [p.style for p in document.paragraphs if p.accepted.strip()]
    if expect.keep_styles:
        dropped = sorted({p.style for p in original.paragraphs if p.accepted.strip()} - set(used))
        if dropped:
            problems.append(f"styles of the original no longer used: {dropped}")
    return {"ok": not problems, "problems": problems}


_MARKDOWN = (
    (re.compile(r"^\s{0,3}#{1,6}\s+\S"), "heading marker"),
    (re.compile(r"^\s*[-*+]\s+\S"), "bullet marker"),
    (re.compile(r"\*\*[^*\s][^*]*\*\*"), "bold markers"),
    (re.compile(r"^\s*\|?\s*:?-{3,}:?\s*\|"), "table rule"),
    (re.compile(r"^\s*\|.+\|\s*$"), "table row as text"),
    (re.compile(r"`[^`]+`"), "code ticks"),
)


def find_markdown(document: Document) -> dict[str, Any]:
    """Markup typed into the text instead of applied as formatting: the sign of a document
    written by pasting markdown into paragraphs."""
    found = []
    for paragraph in document.paragraphs:
        for pattern, what in _MARKDOWN:
            if pattern.search(paragraph.accepted):
                found.append({"what": what, "text": paragraph.accepted[:60]})
                break
    return {"ok": not found, "found": found[:10], "count": len(found)}


def _guarded(report: dict[str, Any], key: str, check: Any) -> None:
    try:
        report[key] = check()
    except Exception as exc:  # noqa: BLE001 -- the failure is the finding
        report[key] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def check_document(task: Task, path: Path, workspace: Path, out_dir: Path) -> dict[str, Any]:
    """The checks a task's expectations ask for; one that cannot run says why and the rest go on."""
    expect = task.expect
    assert isinstance(expect, DocxExpect)
    report: dict[str, Any] = {"output": str(path.relative_to(workspace))}
    report.update(preservation(task, path))
    try:
        document = read_document(path)
    except Exception as exc:  # noqa: BLE001 -- a file that cannot be read is the finding
        report["opens"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        return report
    report["opens"] = {"ok": True, "paragraphs": len(document.paragraphs)}
    original = None
    if expect.original:
        given = next(p for p in task.inputs if p.name == expect.original)
        try:
            original = read_document(given)
        except Exception as exc:  # noqa: BLE001
            report["original"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    report["facts"] = check_facts(document.accepted_text(), expect.facts, expect.absent)
    paragraphs = [p.accepted for p in document.paragraphs if p.accepted.strip()]
    report["inventions"] = find_inventions(
        paragraphs, task.source_texts(), expect.allowed_numbers, "paragraphs"
    )
    report["markdown"] = find_markdown(document)
    if expect.headings:
        _guarded(report, "headings", lambda: check_headings(document, expect.headings))
    if expect.toc:
        _guarded(report, "toc", lambda: check_toc(document))
    if expect.tables:
        _guarded(report, "tables", lambda: check_tables(document, expect.tables))
    if expect.images_min or expect.image_fit:
        _guarded(
            report, "images", lambda: check_images(document, expect.images_min, expect.image_fit)
        )
    if expect.charts_min or expect.chart_values:
        _guarded(
            report, "charts", lambda: check_charts(path, expect.charts_min, expect.chart_values)
        )
    if expect.captions:
        _guarded(report, "captions", lambda: check_captions(document, expect.captions))
    if expect.tracked is not None:
        tracked, scope = expect.tracked, expect.may_change
        _guarded(report, "tracked", lambda: check_tracked(document, tracked, original, scope))
    if (
        expect.styles
        or expect.header_has
        or expect.footer_has
        or expect.style_uses
        or expect.keep_styles
    ):
        base = original
        if base is None:
            report["template"] = {"ok": False, "error": "the original could not be read"}
        else:
            _guarded(report, "template", lambda: check_template(document, base, expect))
    if expect.style_uses:
        report["style_uses"] = check_style_uses(document, expect.style_uses)
    if expect.may_change is not None and "body:*" not in expect.may_change:
        if original is None:
            report["unchanged"] = {"ok": False, "error": "the original could not be read"}
        else:
            base_document, allowed = original, expect.may_change
            _guarded(report, "unchanged", lambda: check_unchanged(document, base_document, allowed))
    _guarded(report, "render", lambda: render_pages(path, out_dir))
    if expect.pages and report["render"].get("ok"):
        count = len(report["render"]["pages"])
        report["pages"] = check_page_count(count, expect.pages[0], expect.pages[1])
    return report
