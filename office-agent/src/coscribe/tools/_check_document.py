"""CheckDocument: one read-only check of a finished Word, Excel, PowerPoint or PDF file, or a Doc,
before it is handed over. Every check reports in one shape (severity, where, problem, evidence,
fix), so the model can fix each finding and the person can open the file at the place it names. A
check that could not run is listed with its reason, never counted as passed."""

from __future__ import annotations

import hashlib
import io
import shutil
import tempfile
import zipfile
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from ..runtime import tool_metadata
from ._doc_marker import doc_front_matter
from ._file_locks import file_lock, locked_by_path
from ._page_check import counted_page_findings
from ._thumbnail import NO_OFFICE_PROGRAM, lay_out_as_pdf
from ._workspace import WorkspaceScope
from .office.doc import docx_markdown, is_doc, read_doc
from .office.docx import docx_from_markdown, review_findings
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
# The export writes a nested list item or quote at the first level, while the PDF indents each
# level of list (1.5em) or quote (1em and its rule). Two levels, of either, still leave the PDF's
# column wider than Word's by more than the app's font is wider than Calibri (about 9%); a third
# would not.
_INDENTS = {"bullet_list": "lists", "ordered_list": "lists", "blockquote": "quotes"}
_NESTING = 2
# What the PDF sets apart, against what the Word file holds of it: fewer in the Word file means the
# export ran some of them into a paragraph (a heading underlined with ===, say), so its count would
# be too low.
_KEPT_APART = {"heading_open": "headings", "list_item_open": "list items", "tr_open": "table rows"}


def verify_delivery(target: Path, checked: dict[Path, str | None]) -> None:
    if target.suffix.lower() not in _BOOKS:
        return
    with file_lock(target):
        if target in checked and checked[target] != _revision(target):
            raise ValueError(f"{target.name} changed. Run CheckDocument again before sending.")


def _revision(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class _Checker:
    """One tool set shares only revision stamps, never cached findings."""

    def __init__(
        self, root: str | Path, state_dir: str | Path | None, extra_readable: Sequence[str | Path],
        checked_workbooks: dict[Path, str | None] | None = None,
    ) -> None:
        self._scope = WorkspaceScope(root, extra_readable=extra_readable)
        self._state_dir = Path(state_dir) if state_dir is not None else None
        self._final = checked_workbooks

    @locked_by_path
    def check(self, path: str) -> dict[str, Any]:
        target = self._scope.resolve(path)
        if self._final is None or target.suffix.lower() not in _BOOKS:
            return self._inspect(path)
        self._final[target] = None
        before = _revision(target)
        result = self._inspect(path)
        result["path"] = self._scope.reference(target)
        result["revision"] = before
        if _revision(target) != before:
            result["not_checked"]["revision"] = "File changed during CheckDocument. Check again."
        else:
            self._final[target] = before
        return result

    def _inspect(self, path: str) -> dict[str, Any]:
        file_path = self._scope.resolve(path)
        if not file_path.is_file():
            raise ValueError(f"No such file: {path}")
        suffix = file_path.suffix.lower()
        source = _doc_source(file_path) if suffix == ".md" else None
        if suffix not in _PACKAGES | {".pdf"} and source is None:
            raise ValueError(
                f"CheckDocument checks Word, Excel, PowerPoint and PDF files and Docs, not {path}."
            )
        report = _Report()
        if source is not None:
            report.run("layout", lambda: self._doc_layout(file_path.stem, source, report))
        elif suffix == ".pdf":
            report.run("layout", lambda: report.paged(*counted_page_findings(file_path)))
        elif not report.run("package", lambda: _package_findings(file_path)) or report.broken:
            report.not_checked["the rest"] = "the file is not a whole Office file"
        elif suffix in _DECKS:
            report.run("slides", lambda: deck_findings(file_path))
        else:
            if suffix in _BOOKS:
                report.run("cells", lambda: report.take(*workbook_findings(file_path)))
            else:
                report.run("review", lambda: review_findings(file_path))
            report.run("layout", lambda: self._layout(file_path, report))
        return {"path": self._scope.relative(file_path), **report.result()}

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
        word = docx_from_markdown(docx_markdown(source))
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
    depth = 0
    for token in _tokens(source):
        kind, _, edge = token.type.rpartition("_")
        if kind in _INDENTS:
            depth += 1 if edge == "open" else -1
            if depth > _NESTING:
                lost["lists or quotes nested more than two deep"] = None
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

    printed = Counter(token.type for token in _tokens(source) if token.type in _KEPT_APART)
    document = Document(io.BytesIO(word))
    styles = [paragraph.style.name if paragraph.style else "" for paragraph in document.paragraphs]
    kept = {
        "heading_open": sum(style == "Title" or style.startswith("Heading") for style in styles),
        "list_item_open": sum(style.startswith("List") for style in styles),
        "tr_open": sum(len(table.rows) for table in document.tables),
    }
    return _listed([name for kind, name in _KEPT_APART.items() if kept[kind] < printed[kind]])


def _tokens(source: str) -> list[Any]:
    """The Doc's body as the editor parses it; its front matter would read as a heading."""
    from markdown_it import MarkdownIt

    lines = source.splitlines(keepends=True)
    body = "".join(lines[doc_front_matter(lines)[1] :])
    return MarkdownIt("commonmark").enable("table").parse(body)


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
    except zipfile.BadZipFile:
        return [_broken("the file is not an Office file (not a ZIP package)", "")]
    findings = []
    if corrupt:
        findings.append(_broken("a part of the file is damaged", corrupt))
    duplicates = sorted(name for name, count in names.items() if count > 1)
    if duplicates:
        findings.append(_broken("parts of the file appear twice", ", ".join(duplicates)))
    return findings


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
    checked_workbooks: dict[Path, str | None] | None = None,
) -> list[Callable[..., Any]]:
    checker = _Checker(root, state_dir, extra_readable, checked_workbooks)

    def check_document(path: str) -> dict[str, Any]:
        """Check a finished Word, Excel, PowerPoint or PDF file or a Doc before handing it over,
        and get what a reader would see wrong, by location. Read-only.

        Checks the file's package (a damaged or doubled part); a Word or Excel file's pages as the
        office program lays them out (an empty page, text past the paper, a last page of a line or
        two), which needs Microsoft Office, WPS or LibreOffice; a workbook cell by cell (a formula
        that shows an error, a number shown as ###, text cut off, a typed number among formulas,
        a chart over cells or another chart); a Word file's tracked changes and open comments
        left in; a deck slide by slide (text off the
        slide or over other text, text that cannot be read, XML PowerPoint would repair, a hidden
        slide) and as a whole (fonts another computer may lack, heavy media); a PDF's pages; a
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
        """
        return checker.check(path=path)

    return [
        tool_metadata(
            check_document, name="CheckDocument", risk_category="READ", category="documents"
        )
    ]
