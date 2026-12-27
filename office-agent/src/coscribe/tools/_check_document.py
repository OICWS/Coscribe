"""CheckDocument: one read-only check of a finished Word, Excel, PowerPoint or PDF file, or a Doc,
before it is handed over. Every check reports in one shape (severity, where, problem, evidence,
fix), so the model can fix each finding and the person can open the file at the place it names. A
check that could not run is listed with its reason, never counted as passed."""

from __future__ import annotations

import io
import shutil
import tempfile
import zipfile
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from coscribe_pptx import check_file
from lxml import etree

from ..runtime import tool_metadata
from ._doc_marker import doc_tokens
from ._file_locks import locked_by_path
from ._page_check import counted_page_findings
from ._revisions import TurnCheck
from ._thumbnail import NO_OFFICE_PROGRAM, lay_out_as_pdf
from ._workspace import WorkspaceScope
from .office.doc import doc_body, is_doc, read_doc
from .office.docx import docx_from_doc, review_findings
from .office.pptx import deck_findings
from .office.xlsx import workbook_findings

_DECKS = {".pptx", ".pptm"}
_BOOKS = {".xlsx", ".xlsm"}
_PACKAGES = {".docx", ".docm"} | _BOOKS | _DECKS
# A deck checked slide by slide can name many problems; past this the rest are counted.
_LISTED = 40
# What the Word export does not lay out as the PDF does, at any depth (a code block inside a quote
# or a list too): a picture becomes a one-line note, a code block's lines and a paragraph's broken
# lines run together into one paragraph, and HTML and link definitions are dropped. Its count would
# be too low.
_LOST_TOKENS = {
    "image": "pictures",
    "fence": "code blocks",
    "code_block": "code blocks",
    "html_block": "HTML",
    "html_inline": "HTML",
    "hardbreak": "line breaks inside a paragraph",
}
_LOST_BLOCKS = {"other": "lines the export leaves out, such as link definitions"}
# Compare actual structures in the export before relying on its layout.
_KEPT_APART = {"heading_open": "headings", "list_item_open": "list items", "tr_open": "table rows"}


class _Checker:
    def __init__(
        self, root: str | Path, state_dir: str | Path | None, extra_readable: Sequence[str | Path]
    ) -> None:
        self._scope = WorkspaceScope(root, extra_readable=extra_readable)
        self._state_dir = Path(state_dir) if state_dir is not None else None

    @locked_by_path
    def check(self, path: str, expected_charts: str = "") -> dict[str, Any]:
        file_path = self._scope.resolve(path)
        if not file_path.is_file():
            raise ValueError(f"No such file: {path}")
        check = TurnCheck("CheckDocument", file_path, expected_charts)
        suffix = file_path.suffix.lower()
        source = _doc_source(file_path) if suffix == ".md" else None
        if suffix not in _PACKAGES | {".pdf"} and source is None:
            raise ValueError(
                f"CheckDocument checks Word, Excel, PowerPoint and PDF files and Docs, not {path}."
            )
        if expected_charts and suffix not in _DECKS:
            raise ValueError("expected_charts is for PowerPoint files only")
        if previous := check.previous():
            return previous
        report = _Report()
        if source is not None:
            report.run("layout", lambda: self._doc_layout(file_path.stem, source, report))
        elif suffix == ".pdf":
            report.run("layout", lambda: report.paged(*counted_page_findings(file_path)))
        elif not report.run("package", lambda: _package_findings(file_path)) or report.broken:
            report.not_checked["the rest"] = "the file is not a whole Office file"
        elif suffix in _DECKS:
            report.run("slides", lambda: report.deck(file_path, expected_charts))
        else:
            if suffix in _BOOKS:
                report.run("cells", lambda: report.take(*workbook_findings(file_path)))
            else:
                report.run("review", lambda: review_findings(file_path))
            report.run("layout", lambda: self._layout(file_path, report))
        result = {"path": self._scope.relative(file_path), **report.result()}
        if not report.not_checked:
            check.remember(result)
        return result

    def _layout(self, file_path: Path, report: _Report) -> list[dict[str, Any]] | str:
        out_dir = Path(tempfile.mkdtemp(prefix="coscribe_check_"))
        try:
            pdf_path = out_dir / f"{file_path.stem}.pdf"
            if not lay_out_as_pdf(file_path, pdf_path, self._state_dir):
                return NO_OFFICE_PROGRAM
            return report.paged(*counted_page_findings(pdf_path))
        finally:
            shutil.rmtree(out_dir, ignore_errors=True)

    def _doc_layout(self, stem: str, source: str, report: _Report) -> list[dict[str, Any]] | str:
        """A Doc's pages are counted on its Word export: the PDF the app prints of it is set in the
        same type on narrower margins, so a Doc whose export fits a page fits that page as a PDF."""
        lost = _lost_in_export(source)
        if lost:
            return (
                f"the Doc has {lost}, which its Word export does not lay out as its PDF does, "
                "so its pages could not be counted"
            )
        word = docx_from_doc(doc_body(source))
        run_together = _run_together(source, word)
        if run_together:
            return (
                f"the Doc's Word export runs some of its {run_together} into other text, which its "
                "PDF keeps apart, so its pages could not be counted"
            )
        out_dir = Path(tempfile.mkdtemp(prefix="coscribe_check_"))
        try:
            word_path = out_dir / f"{stem}.docx"
            word_path.write_bytes(word)
            return self._layout(word_path, report)
        finally:
            shutil.rmtree(out_dir, ignore_errors=True)


def _lost_in_export(source: str) -> str:
    lost: dict[str, None] = {}
    for token in doc_tokens(source):
        # A chart at the top level is drawn by the export as a native chart, not run together.
        info = token.info.strip().split(" ")[0].lower()
        chart = token.type == "fence" and token.level == 0 and info == "chart"
        for found in [token, *(token.children or [])]:
            if found.type in _LOST_TOKENS and not chart:
                lost[_LOST_TOKENS[found.type]] = None
    kinds = {block.kind for block in read_doc(source).blocks}
    lost.update((name, None) for kind, name in _LOST_BLOCKS.items() if kind in kinds)
    return _listed([*lost])


def _run_together(source: str, word: bytes) -> str:
    from docx import Document

    printed = Counter(token.type for token in doc_tokens(source) if token.type in _KEPT_APART)
    document = Document(io.BytesIO(word))
    styles = [paragraph.style.name if paragraph.style else "" for paragraph in document.paragraphs]
    numbered = "./w:pPr/w:numPr/w:numId[@w:val!='0']"
    kept = {
        "heading_open": sum(style == "Title" or style.startswith("Heading") for style in styles),
        # A numbered heading is both a heading and a list item.
        "list_item_open": sum(
            style.startswith("List") or (style.startswith("Heading") and bool(p._p.xpath(numbered)))
            for style, p in zip(styles, document.paragraphs, strict=True)
        ),
        "tr_open": sum(len(table.rows) for table in document.tables),
    }
    return _listed([name for kind, name in _KEPT_APART.items() if kept[kind] < printed[kind]])


def _listed(names: list[str]) -> str:
    *rest, last = names or [""]
    return f"{', '.join(rest)} and {last}" if rest else last


def _doc_source(file_path: Path) -> str | None:
    source = file_path.read_text(encoding="utf-8", errors="replace")
    return source if is_doc(source) else None


class _Report:
    def __init__(self) -> None:
        self.checked: list[str] = []
        self.not_checked: dict[str, str] = {}
        self.findings: list[dict[str, Any]] = []
        self.pages: int | None = None
        self.charts: list[dict[str, Any]] = []

    def deck(self, path: Path, expected_charts: str) -> list[dict[str, Any]]:
        report = check_file(path, expected_charts)
        self.charts = report.charts
        for chart in self.charts:
            # A confirmed mismatch can coexist with another binding we could not check.
            if chart.get("incomplete") or "unchecked" in (chart["data"], chart["schema"]):
                name = f"slide {chart['slide']} chart shape {chart['shape']}"
                self.not_checked[name] = "incomplete chart check, see slide warnings"
        return deck_findings(report)

    @property
    def broken(self) -> bool:
        return any(finding["severity"] == "error" for finding in self.findings)

    def paged(self, pages: int, findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A layout's findings, its page count noted on the way."""
        self.pages = pages
        return findings

    def take(
        self, findings: list[dict[str, Any]], not_checked: dict[str, str]
    ) -> list[dict[str, Any]]:
        """A check's findings, its parts that could not run noted on the way."""
        self.not_checked.update(not_checked)
        return findings

    def run(self, name: str, check: Callable[[], list[dict[str, Any]] | str]) -> bool:
        """A check returns its findings, or why it could not run."""
        try:
            found = check()
        # A file the reader cannot open is a finding about the file, not a failure of the tool.
        except Exception as exc:
            found = f"it could not be read ({type(exc).__name__}: {exc})"
        if isinstance(found, str):
            self.not_checked[name] = found
            return False
        self.checked.append(name)
        self.findings += found
        return True

    def result(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "checked": self.checked,
            "not_checked": self.not_checked,
            "findings": self.findings[:_LISTED],
        }
        if self.charts:
            result["charts"] = self.charts
        if self.pages is not None:
            result["pages"] = self.pages
        if len(self.findings) > _LISTED:
            result["findings_not_listed"] = len(self.findings) - _LISTED
        return result


def _package_findings(file_path: Path) -> list[dict[str, Any]]:
    try:
        with zipfile.ZipFile(file_path) as archive:
            names = Counter(info.filename for info in archive.infolist() if not info.is_dir())
            corrupt = archive.testzip()
            declared = _declared_twice(archive)
    except zipfile.BadZipFile:
        return [_broken("the file is not an Office file (not a ZIP package)", "")]
    findings = []
    if corrupt:
        findings.append(_broken("a part of the file is damaged", corrupt))
    duplicates = sorted(name for name, count in names.items() if count > 1)
    if duplicates:
        findings.append(_broken("parts of the file appear twice", ", ".join(duplicates)))
    if declared:
        findings.append(_broken("parts of the file are declared twice", ", ".join(declared)))
    return findings


def _declared_twice(archive: zipfile.ZipFile) -> list[str]:
    """The parts `[Content_Types].xml` names more than once; names there ignore case."""
    if "[Content_Types].xml" not in archive.namelist():
        return []
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    root = etree.fromstring(archive.read("[Content_Types].xml"), parser)
    names = Counter(node.get("PartName", "").lower() for node in root.iterfind("{*}Override"))
    return sorted(name.lstrip("/") for name, count in names.items() if count > 1)


def _broken(problem: str, evidence: str) -> dict[str, Any]:
    finding = {
        "severity": "error",
        "where": {"part": evidence or "package"},
        "problem": problem,
        "fix": "write the file again from its source; an office program may refuse to open it",
    }
    if evidence:
        finding["evidence"] = evidence
    return finding


def build_check_document_tools(
    root: str | Path,
    *,
    state_dir: str | Path | None = None,
    extra_readable: Sequence[str | Path] = (),
) -> list[Callable[..., Any]]:
    checker = _Checker(root, state_dir, extra_readable)

    def check_document(path: str, expected_charts: str = "") -> dict[str, Any]:
        """Check a finished Word, Excel, PowerPoint or PDF file or a Doc before handing it over,
        and get what a reader would see wrong, by location. Read-only.

        Checks the file's package (a damaged or doubled part); a Word or Excel file's pages as the
        office program lays them out (an empty page, text past the paper, a last page of a line or
        two), which needs Microsoft Office, WPS or LibreOffice; a workbook cell by cell (a formula
        that shows an error, a number shown as ###, text cut off, a typed number among formulas,
        a chart over cells or another chart); a Word file's tracked changes and open comments
        left in; a deck slide by slide (text off the slide, over other text or out of its card,
        text that cannot be read, XML PowerPoint would repair, a hidden slide) and as a whole (a
        small line above the titles, fonts another computer may lack, heavy media); a PDF's pages; a
        Doc's pages, counted on its Word export (the app's PDF of a Doc is set in the same type
        on a larger area of the page; not a Doc whose export lays it out differently, such as one
        with pictures, code blocks, HTML, link definitions or line breaks inside a paragraph).

        Returns `checked` (the checks that ran), `not_checked` (each check that could not run, and
        why: never read it as a pass), `pages` (how many, once the pages were laid out), and
        `findings`, each with `severity` (`error`: fix it; `warning`: judge it), `where` (`page`,
        `slide`, `sheet` and `cell`, or `part`), `problem`, and `evidence` and `fix` where the
        check knows them. Fix the errors, then check again.

        Args:
            path: the file, relative to the workspace root
            expected_charts: optional JSON array of PowerPoint targets. Example entry
                {"slide":1,"shape":2,"chart":"ppt/charts/chart1.xml","workbook":"ppt/embeddings/book.xlsx",
                "series":1,"role":"val","formula":"Sheet1!$B$2:$B$3","values":[135,80]}.
                Use slide and series order from 1, shape ID and exact stored paths and formulas.
                Without targets, charts reports schema and cache vs embedded cells only.
                A successful PreviewSlides only confirms rendering.
        """
        return checker.check(path=path, expected_charts=expected_charts)

    return [
        tool_metadata(
            check_document, name="CheckDocument", risk_category="READ", category="documents"
        )
    ]
