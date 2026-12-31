from __future__ import annotations

from functools import cached_property
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from coscribe_pdf import read_pages

from ..._file_locks import locked_by_path
from ..._revisions import Revisions, _digest, observations
from ..._thumbnail import render_thumbnail
from ..._workspace import WorkspaceScope
from ..markdown_blocks import parse_blocks, parse_inline_runs
from ..table_layout import _CJK_RE, _table_layout
from ..toolkit import WorkspaceToolkit
from .approved import _active
from .cyrillic import cyrillic_runs
from .fonts import _pdf_cjk_font
from .verified import PdfEdit, PdfWrite


class PdfToolkit(WorkspaceToolkit):
    @cached_property
    def _pdf_revisions(self) -> Revisions:
        return {}

    @locked_by_path
    def read_pdf(self, path: str, start_page: int = 1, end_page: int = 0) -> str:
        file_path = self._check_readable(path)
        revision = _digest(file_path)
        pages = []
        radicals = []
        for page in read_pages(file_path, start_page, end_page):
            pages.append(f"--- Page {page.number} ---\n{page.text.strip()}")
            if page.cjk_radicals:
                radicals.append(page.number)
        if radicals:
            pages.append(
                f"(Pages {radicals}: Chinese text here comes out as radicals such as ⽬ for 目, "
                "so copying or searching it fails. EditPdf repairs that when it saves.)"
            )
        observations(self._pdf_revisions)[file_path] = revision
        return "\n\n".join(pages)

    @WorkspaceScope.making()
    def modify_pdf(self, path: str, ops: list[dict[str, Any]], save_as: str = "") -> dict[str, Any]:
        # A copy needs only to read the source, which may be in a folder shared read-only.
        source = self._check_readable(path) if save_as else self._check_editable(path)
        target = self._check_writable(save_as, overwrite=True) if save_as else source
        if not isinstance(ops, list) or not all(isinstance(op, dict) for op in ops):
            raise ValueError("ops must be a list of objects, each with an op")
        if target == source and any(op.get("op") == "keep" for op in ops):
            raise ValueError("Use save_as with a different file to extract pages.")
        if approved := _active.get():
            report = approved.apply(source, target, self._check_readable(ops[0]["from"]))
            return {"path": self._scope.relative(target), **report}
        write = PdfEdit(self._scope, path, save_as, ops)
        revisions = observations(self._pdf_revisions)
        for key, file in {**write.files.inputs, "target": target}.items():
            if file in revisions and revisions[file].hex() != write.evidence["base"][key]:
                raise ValueError(write.changed)
        report = write.commit(write.files)
        revisions[target] = bytes.fromhex(write.evidence["expected"])
        return {"path": self._scope.relative(target), **report}

    @WorkspaceScope.making()
    def write_pdf(self, path: str, content: str, overwrite: bool = True) -> dict[str, object]:
        from reportlab.lib import colors
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import (
            PageBreak,
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )

        file_path = self._check_writable(path, overwrite)
        write = PdfWrite(self._scope, path, "WritePdf", overwrite, "")
        revisions = observations(self._pdf_revisions)
        if (
            file_path in revisions
            and revisions[file_path].hex() != write.evidence["base"]["target"]
        ):
            raise ValueError(write.changed)
        styles = getSampleStyleSheet()
        # reportlab's built-in fonts have no Chinese/Japanese/Korean glyphs:
        # such text came out as black boxes with no error.
        cjk_font = _pdf_cjk_font() if _CJK_RE.search(content) else None
        normal = ParagraphStyle(
            "CoscribeNormal", parent=styles["Normal"], fontName=cjk_font or "Helvetica"
        )
        bullet_style = ParagraphStyle("CoscribeBullet", parent=normal, leftIndent=18)
        cell_style = ParagraphStyle("CoscribeCell", parent=normal, fontSize=9, leading=11)

        def rich(text: str, *, base_face: str = "") -> str:
            """`text` with its **bold**/*italic* markers as reportlab tags."""
            out = []
            for run_text, bold, italic in parse_inline_runs(text):
                piece = _xml_escape(run_text)
                if not cjk_font:
                    piece = cyrillic_runs(
                        piece,
                        bold=bold or "Bold" in base_face,
                        italic=italic or "Oblique" in base_face,
                    )
                if bold:
                    piece = f"<b>{piece}</b>"
                if italic:
                    piece = f"<i>{piece}</i>"
                out.append(piece)
            return "".join(out)

        flowables: list[Any] = []
        for block in parse_blocks(content):
            if block.kind == "heading":
                parent = styles[f"Heading{block.level}"]
                heading_style = ParagraphStyle(
                    f"CoscribeHeading{block.level}",
                    parent=parent,
                    fontName=cjk_font or parent.fontName,
                )
                flowables.append(
                    Paragraph(rich(block.text, base_face=parent.fontName), heading_style)
                )
            elif block.kind == "bullet":
                # Plain ASCII, not "•" -- reportlab's default font maps
                # the unicode bullet glyph in a way pdfplumber/pypdf both
                # mis-render on read-back (a stray "(cid:127)" or a dropped
                # character), confirmed while testing the write/read round trip.
                flowables.append(Paragraph(f"- {rich(block.text)}", bullet_style))
            elif block.kind == "number":
                numbered_text = f"{block.ordinal}. {rich(block.text)}"
                flowables.append(Paragraph(numbered_text, bullet_style))
            elif block.kind == "pagebreak":
                flowables.append(PageBreak())
                continue
            elif block.kind == "table" and block.rows:
                # Paragraph cells wrap; a plain string cell runs off the page.
                table = Table(
                    [[Paragraph(rich(str(c)), cell_style) for c in row] for row in block.rows],
                    colWidths=_table_layout(block.rows, 451, [9], padding=12)[1],
                    # A row taller than a page goes on over the next one.
                    splitInRow=1,
                )
                table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey)]))
                flowables.append(table)
            else:
                flowables.append(Paragraph(rich(block.text), normal))
            flowables.append(Spacer(1, 6))

        SimpleDocTemplate(write.package).build(flowables)
        report = write.commit(write.files)
        revisions[file_path] = bytes.fromhex(write.evidence["expected"])
        preview_path, preview_skipped_reason = render_thumbnail(file_path, self._state_dir)
        return {
            "path": self._scope.relative(file_path),
            "bytes_written": file_path.stat().st_size,
            **report,
            "preview_path": preview_path,
            "preview_skipped_reason": preview_skipped_reason,
        }
