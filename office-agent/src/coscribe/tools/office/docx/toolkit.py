from __future__ import annotations

from collections.abc import Iterator, Sequence
from io import BytesIO
from itertools import count
from pathlib import Path
from typing import Any

from coscribe_docx import (
    MAX_FIELDS,
    MAX_PARAGRAPHS,
    DocumentSnapshot,
    EditResult,
    FormAnswer,
    FormSnapshot,
    ParagraphReplacement,
    edit_copy,
    fill_copy,
    inspect_file,
    inspect_form_file,
)
from coscribe_docx.package import Package
from coscribe_ooxml import assert_wml_valid, upright_picture

from ..._document_commit import publish_copy, reserve_files
from ..._file_locks import locked_by_path
from ..._output_truncation import cap_read_output
from ..._page_check import checked_pages
from ..._revisions import WholeFileWrite
from ..._thumbnail import render_thumbnail
from ..doc_body import DocBody
from ..toolkit import WorkspaceToolkit
from ._doc_body import DocWriter
from ._edit_text import edit_paragraph_text
from ._form import marked_copy
from ._named_styles import ListStyles, body_style
from ._review import add_comments, edit_review, read_review, unused_comment_ids
from ._structure import (
    _title_tocs,
    add_blocks,
    apply_operations,
    describe,
    finish_tocs,
    summary,
)
from ._style import (
    EAST_ASIAN_FONT,
    LATIN_FONT,
    TITLE_STYLE,
    apply_house_style,
    document_language,
    match_doc_digits,
)
from ._tables import tables_in_two_pieces
from ._tracked import not_settled, other_changes, revisions, settle
from ._unshown import unshown_objects
from ._verified import ParagraphEdit, WordEdit
from ._xml import (
    _apply_page_setup,
    _ChangeIdCounter,
    _clear_body,
    _mark_body_deleted,
    _new_comment_anchor,
    _section_at,
    _text_column_emu,
    _toc_result_paragraphs,
)


def _title_first_heading(document: Any, written: Any) -> None:
    """A document that opens with a `#` heading opens with its title: set in the Title style,
    it stands apart from the section headings and stays out of a contents list."""
    from docx.oxml.ns import qn

    first = written.elements[0] if written.elements else None
    style = first.find(f"{qn('w:pPr')}/{qn('w:pStyle')}") if first is not None else None
    if style is None or style.get(qn("w:val")) != "Heading1":
        return
    style.set(qn("w:val"), document.styles[TITLE_STYLE].style_id)
    written.headings.pop(0)


def _story_text(story: Any) -> str:
    """A header's or footer's text, content controls included (python-docx's paragraph text
    leaves out what sits in a content control, which is where Word's designs keep theirs). A
    text box is written twice, as a drawing and as its VML fallback; the fallback is skipped."""
    from docx.oxml.ns import qn

    fallback = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
    return "".join(
        t.text or ""
        for t in story.part.element.iter(qn("w:t"))
        if not any(a.tag == fallback for a in t.iterancestors())
    )


def docx_from_doc(body: DocBody) -> bytes:
    """A Word file of a Doc's content in the house style, as bytes and without touching the
    workspace: for an export."""
    import io

    from docx import Document

    document = Document()
    apply_house_style(document, language=document_language("", body.words))
    DocWriter(document).write(body)
    match_doc_digits(document)
    assert_wml_valid(document.element, "docx_from_doc")
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


@locked_by_path
def inspect_docx(
    toolkit: DocxToolkit, /, path: str, *, offset: int = 0, limit: int = MAX_PARAGRAPHS
) -> DocumentSnapshot:
    """Exact edit anchors under the same read scope as the document views."""
    return inspect_file(toolkit._check_readable(path), offset=offset, limit=limit)


def _copy_target(toolkit: DocxToolkit, path: str) -> Path:
    # _check_writable creates missing parents even for a refused edit. These
    # copy APIs require a fresh name in a directory that already exists.
    target = toolkit._scope.resolve(path, write=True)
    if target.is_dir():
        raise ValueError(f"Path is a directory: {path}")
    if target.exists():
        raise FileExistsError(f"File already exists: {path}")
    if not target.parent.is_dir():
        raise ValueError("The output directory does not exist.")
    return target


def edit_docx_copy(
    toolkit: DocxToolkit,
    /,
    path: str,
    output_path: str,
    revision: str,
    operations: Sequence[ParagraphReplacement],
) -> EditResult:
    """A new copy under the app's existing grants and file reservations."""
    source = toolkit._check_readable(path)
    target = _copy_target(toolkit, output_path)
    with reserve_files(source, target):
        return edit_copy(source, target, revision, operations, publish=publish_copy)


@locked_by_path
def inspect_docx_form(
    toolkit: DocxToolkit, /, path: str, *, offset: int = 0, limit: int = MAX_FIELDS
) -> FormSnapshot:
    """Inspect native form fields under the workspace read grant."""
    return inspect_form_file(toolkit._check_readable(path), offset=offset, limit=limit)


def fill_docx_form_copy(
    toolkit: DocxToolkit,
    /,
    path: str,
    output_path: str,
    revision: str,
    operations: Sequence[FormAnswer],
) -> EditResult:
    """Bind both paths under the app's grants before filling a separate copy."""
    source = toolkit._check_readable(path)
    target = _copy_target(toolkit, output_path)
    with reserve_files(source, target):
        return fill_copy(source, target, revision, operations, publish=publish_copy)


class DocxToolkit(WorkspaceToolkit):
    @locked_by_path
    def read_docx(self, path: str, view: str = "text") -> str:
        import mammoth
        from markdownify import markdownify

        file_path = self._check_readable(path)
        # The cap cuts the document's own text, never the notes after it.
        rest = "Grep or a script (python-docx) reaches the rest without reading it all"
        if view == "structure":
            from docx import Document

            return cap_read_output(describe(Document(str(file_path)), file_path.read_bytes()), rest)
        if view != "text":
            raise ValueError('view is "text" or "structure"')
        # A form's check boxes, prompts and empty cells have no markdown: their marks do.
        data, places = marked_copy(file_path.read_bytes())
        with BytesIO(data) as docx_file:
            # A document's title reads back as `#`, the way WriteDocument takes it.
            # A picture becomes a short marker: inline as base64 it can fill most of the read
            # and push the notes at the end past where the model stops reading.
            html = mammoth.convert_to_html(
                docx_file,
                style_map="p[style-name='Title'] => h1:fresh",
                convert_image=mammoth.images.img_element(
                    lambda image: {
                        "src": "",
                        "alt": image.alt_text or f"picture ({image.content_type})",
                    }
                ),
            ).value
        text = markdownify(html, heading_style="ATX", bullets="-", table_infer_header=True).strip()
        text = cap_read_output(text, rest)
        from docx import Document

        document = Document(str(file_path))
        text += places + unshown_objects(document)
        pieces = tables_in_two_pieces(document)
        if pieces:
            starts = "; ".join(f'"{start}"' for start in pieces)
            text += (
                f"\n\nA table follows the table above it directly (the one starting {starts}): "
                "if they are one table shown in two pieces, EditDocumentStructure's join_tables "
                "joins them, keeping both tables' columns and what their cells hold."
            )
        return text

    @locked_by_path
    def write_docx(
        self,
        path: str,
        content: str,
        overwrite: bool = True,
        template_path: str = "",
        page_size: str = "",
        orientation: str = "",
        track_changes: bool = False,
        change_author: str = "Coscribe",
        comment_author: str = "Coscribe",
        language: str = "",
    ) -> dict[str, object]:
        from docx import Document

        self._check_writable(path, overwrite)
        if template_path:
            self._check_readable(template_path)
        write = WholeFileWrite(self._scope, path, "WriteDocument", overwrite, template_path)
        file_path = write.files.target
        doc_language = document_language(language, content)
        change_ids = _ChangeIdCounter()
        comment_ids: Iterator[int] = count()
        if write.template is not None:
            document = Document(write.template)
            change_ids = _ChangeIdCounter.after(document)
            comment_ids = unused_comment_ids(write.template.getvalue())
            lists = ListStyles(document)
            if track_changes:
                _mark_body_deleted(document, change_author, change_ids)
            else:
                _clear_body(document)
        else:
            document = Document()
            apply_house_style(document, language=doc_language)
            lists = ListStyles(document)

        if page_size or orientation:
            _apply_page_setup(document, page_size, orientation)
        author = change_author if track_changes else None
        written = add_blocks(document, content, author, change_ids, lists=lists)
        if not template_path:
            _title_first_heading(document, written)
        _title_tocs(document, written, named=True)
        # Written only now, so the TOC also lists the headings after its marker.
        has_toc = finish_tocs(document, written.tocs, written.headings, author, change_ids)
        comments = {}
        for paragraph_element, text in written.comments:
            comment_id = next(comment_ids)
            _new_comment_anchor(paragraph_element, str(comment_id))
            comments[comment_id] = text

        template = write.template
        assert_wml_valid(
            document.element,
            "WriteDocument",
            before=None if template is None else lambda: Document(template).element,
        )

        document.save(write.package)
        if comments:
            commented = add_comments(write.package.getvalue(), comment_author, comments)
            write.package.seek(0)
            write.package.truncate()
            write.package.write(commented)

        report = write.commit(write.files)

        check: dict[str, Any] = {}
        preview_path, preview_skipped_reason = render_thumbnail(file_path, self._state_dir, check)
        return {
            "path": self._scope.relative(file_path),
            "bytes_written": file_path.stat().st_size,
            "preview_path": preview_path,
            "preview_skipped_reason": preview_skipped_reason,
            "page_check": checked_pages(check, preview_skipped_reason),
            "has_toc": has_toc,
            "comments_added": len(comments),
            "tracked_changes": track_changes,
            **report,
        }

    def _save_edit(self, edit: WordEdit) -> dict[str, object]:
        report = edit.commit(edit.files)
        return {**report, **self._preview(edit.files.target)}

    def _preview(self, file_path: Path) -> dict[str, object]:
        check: dict[str, Any] = {}
        preview_path, preview_skipped_reason = render_thumbnail(file_path, self._state_dir, check)
        return {
            "path": self._scope.relative(file_path),
            "bytes_written": file_path.stat().st_size,
            "preview_path": preview_path,
            "preview_skipped_reason": preview_skipped_reason,
            "page_check": checked_pages(check, preview_skipped_reason),
        }

    @locked_by_path
    def edit_docx_structure(
        self,
        path: str,
        operations: list[dict[str, str]],
        output_path: str = "",
        track_changes: bool = False,
        author: str = "Coscribe",
    ) -> dict[str, object]:
        if not operations:
            raise ValueError("operations is empty")
        source = self._check_readable(path) if output_path else self._check_editable(path)
        target = self._check_writable(output_path, overwrite=False) if output_path else source
        edit = WordEdit(source, "EditDocumentStructure", target)
        document = edit.document
        change_ids = _ChangeIdCounter.after(document)
        done = apply_operations(document, operations, author if track_changes else None, change_ids)
        return {**self._save_edit(edit), "done": done, "document": summary(document)}

    @locked_by_path
    def add_docx_chart(
        self,
        path: str,
        chart_type: str,
        data: str,
        title: str = "",
        after_text: str = "",
        caption: str = "",
        width: float = 0.0,
        height: float = 3.2,
    ) -> dict[str, object]:
        from docx.shared import Emu, Inches

        from ..._chart_data import CHART_TYPES, parse_chart_table
        from ..._docx_chart import add_chart_paragraph

        if chart_type not in CHART_TYPES:
            raise ValueError(
                f"Unknown chart_type {chart_type!r}. Use one of: {', '.join(sorted(CHART_TYPES))}"
            )
        categories, series = parse_chart_table(data, "AddDocumentChart")
        if chart_type == "pie" and len(series) > 1:
            raise ValueError("pie charts take exactly one data column plus the category column")

        edit = WordEdit(self._check_editable(path), "AddDocumentChart")
        document = edit.document
        # Never wider than the text column: a chart sized for a slide runs
        # off the page edge in a portrait document.
        anchor = self._anchor(document, after_text)
        column = _text_column_emu(_section_at(document, anchor)) or int(Inches(6))
        width_emu = min(int(Inches(width)), column) if width > 0 else column
        paragraph = add_chart_paragraph(
            document,
            chart_type,
            categories,
            series,
            title,
            width_emu,
            int(Emu(int(Inches(height)))),
            (body_style(document).font.name or LATIN_FONT, EAST_ASIAN_FONT),
        )
        self._place_after(document, paragraph, anchor, caption)
        return self._save_edit(edit)

    @locked_by_path
    def add_docx_image(
        self,
        path: str,
        image_path: str,
        after_text: str = "",
        caption: str = "",
        width: float = 0.0,
    ) -> dict[str, object]:
        from docx.shared import Emu, Inches

        image_file = self._check_readable(image_path)
        edit = WordEdit(self._check_editable(path), "AddDocumentImage", asset=image_file)
        document = edit.document
        anchor = self._anchor(document, after_text)
        column = _text_column_emu(_section_at(document, anchor)) or int(Inches(6))
        paragraph = document.add_paragraph()
        run = paragraph.add_run()
        try:
            picture = run.add_picture(BytesIO(upright_picture(image_file.read_bytes())))
        except Exception as error:  # python-docx raises UnrecognizedImageError
            raise ValueError(f"{image_path} is not a PNG, JPEG, GIF or BMP image") from error
        # A stream has no filename for python-docx to name the picture by.
        picture._inline.graphic.graphicData.pic.nvPicPr.cNvPr.name = image_file.name
        target = min(int(Inches(width)), column) if width > 0 else min(picture.width, column)
        picture.height = Emu(int(picture.height * target / picture.width))
        picture.width = Emu(target)
        self._place_after(document, paragraph, anchor, caption)
        return self._save_edit(edit)

    @locked_by_path
    def embed_docx_file(
        self, path: str, file_path: str, after_text: str = "", in_cell_beside: str = ""
    ) -> dict[str, object]:

        from ._embed import embed_file

        if after_text and in_cell_beside:
            raise ValueError("Give after_text or in_cell_beside, not both.")
        source = self._check_readable(file_path)
        edit = WordEdit(self._check_editable(path), "EmbedDocumentFile", asset=source)
        placed = embed_file(
            edit.document, source.name, source.read_bytes(), after_text, in_cell_beside
        )
        return {**self._save_edit(edit), **placed}

    @locked_by_path
    def insert_word_design(
        self,
        path: str,
        gallery: str,
        name: str = "",
        fields: dict[str, str] | None = None,
        near_text: str = "",
    ) -> dict[str, object]:
        import tempfile

        from docx import Document

        from . import _designs

        if gallery not in _designs.GALLERIES:
            raise ValueError(f"gallery is one of {', '.join(_designs.GALLERIES)}, not {gallery!r}")
        target = self._check_editable(path)
        if not _designs.word_installed():
            return {
                "inserted": False,
                "reason": "Word's gallery designs come from Microsoft Word, which is not "
                "installed here. Build the header or footer by hand (the Word Documents skill) "
                "and tell the person it is not Word's own design.",
            }
        with tempfile.TemporaryDirectory() as scratch:
            if not name:
                designs = _designs.list_designs(gallery, Path(scratch))
                return {"gallery": gallery, "designs": designs}
            work = Path(scratch) / f"edit{target.suffix}"
            edit = WordEdit(target, "InsertWordDesign")
            edit.design = (_designs.PLACES[gallery], near_text)
            work.write_bytes(edit.original)
            unfilled = _designs.insert_design(
                work, gallery, name, near_text, dict(fields or {}), Path(scratch)
            )
            edit.candidate = work.read_bytes()
            result = edit.commit(edit.files)
        edited = Document(str(target))
        section = edited.sections[0]
        check: dict[str, Any] = {}
        preview_path, preview_skipped_reason = render_thumbnail(target, self._state_dir, check)
        return {
            **result,
            "inserted": True,
            "path": self._scope.relative(target),
            "header": _story_text(section.header),
            "footer": _story_text(section.footer),
            "fields_not_in_design": unfilled,
            "preview_path": preview_path,
            "preview_skipped_reason": preview_skipped_reason,
            "page_check": checked_pages(check, preview_skipped_reason),
        }

    @staticmethod
    def _anchor(document: Any, after_text: str) -> Any:
        """The paragraph named by `after_text`; None for the end of the document."""
        if not after_text:
            return None
        # A contents list's copies of headings are not places.
        skipped = _toc_result_paragraphs(document.element.body)
        others = [p for p in document.paragraphs if p._p not in skipped]  # noqa: SLF001
        wanted = after_text.strip()
        exact = [p for p in others if p.text.strip() == wanted]
        matches = exact or [p for p in others if wanted in p.text]
        if not matches:
            raise ValueError(f"No paragraph contains {after_text!r}; nothing was added.")
        if len(matches) > 1:
            raise ValueError(
                f"{len(matches)} paragraphs contain {after_text!r}; give more of the "
                "text so it names one."
            )
        return matches[0]._p  # noqa: SLF001

    @staticmethod
    def _place_after(document: Any, paragraph: Any, anchor: Any, caption: str) -> None:
        """Centre `paragraph`, add its caption, and move both after `anchor`
        (without one they stay at the end)."""
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        last = paragraph
        if caption:
            caption_paragraph = document.add_paragraph()
            run = caption_paragraph.add_run(caption)
            run.italic = True
            caption_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            last = caption_paragraph
        if anchor is None:
            return
        anchor.addnext(paragraph._p)  # noqa: SLF001
        if last is not paragraph:
            paragraph._p.addnext(last._p)  # noqa: SLF001

    @locked_by_path
    def insert_docx_text(
        self,
        path: str,
        text: str,
        context_before: str,
        context_after: str = "",
        track_changes: bool = True,
        author: str = "Coscribe",
        ignore_case: bool = False,
    ) -> dict[str, object]:
        if not context_before:
            raise ValueError(
                "context_before is required -- it names the existing text to "
                "insert after; context_after alone cannot locate an insertion point"
            )
        edit = ParagraphEdit(self._check_editable(path), "InsertDocumentText")
        host, para_id = edit.locate(context_before, "", context_after, ignore_case)
        result = host.insert_text(
            para_id,
            text,
            author=author,
            context_before=context_before,
            context_after=context_after,
            ignore_case=ignore_case,
            tracked=track_changes,
        )
        result.update(self._save_edit(edit))
        return result

    @locked_by_path
    def delete_docx_text(
        self,
        path: str,
        text: str,
        context_before: str = "",
        context_after: str = "",
        track_changes: bool = True,
        author: str = "Coscribe",
        ignore_case: bool = False,
    ) -> dict[str, object]:
        edit = ParagraphEdit(self._check_editable(path), "DeleteDocumentText")
        host, para_id = edit.locate(text, context_before, context_after, ignore_case)
        result = host.delete_text(
            para_id,
            text,
            author=author,
            context_before=context_before,
            context_after=context_after,
            ignore_case=ignore_case,
            tracked=track_changes,
        )
        result.update(self._save_edit(edit))
        return result

    @locked_by_path
    def replace_docx_text(
        self,
        path: str,
        find: str,
        replace: str,
        context_before: str = "",
        context_after: str = "",
        track_changes: bool = True,
        author: str = "Coscribe",
        ignore_case: bool = False,
    ) -> dict[str, object]:
        edit = ParagraphEdit(self._check_editable(path), "ReplaceDocumentText")
        host, para_id = edit.locate(find, context_before, context_after, ignore_case)
        result = host.replace_text(
            para_id,
            find=find,
            replace=replace,
            author=author,
            context_before=context_before,
            context_after=context_after,
            ignore_case=ignore_case,
            tracked=track_changes,
        )
        result.update(self._save_edit(edit))
        return result

    @locked_by_path
    def edit_docx_text(self, path: str, edits: list[dict[str, Any]]) -> dict[str, object]:
        """Edit and MultiEdit on a Word file: plain replacements inside paragraphs, saved once
        and only when every edit applies."""
        edit = ParagraphEdit(self._check_editable(path), "Edit" if len(edits) == 1 else "MultiEdit")
        replacements, plain = edit_paragraph_text(edit.document.element, edits, edit.plans)
        result: dict[str, object] = {"replacements": replacements}
        if plain:
            result["note"] = "old_text matched once Read's markdown marks were left out."
        result.update(self._save_edit(edit))
        return result

    @locked_by_path
    def accept_docx_tracked_changes(self, path: str, author: str = "") -> dict[str, object]:
        return self._settle(WordEdit(self._check_editable(path), "AcceptTrackedChanges"), author)

    @locked_by_path
    def reject_docx_tracked_changes(self, path: str, author: str = "") -> dict[str, object]:
        return self._settle(WordEdit(self._check_editable(path), "RejectTrackedChanges"), author)

    def _settle(self, edit: WordEdit, author: str) -> dict[str, object]:
        accept = edit.action == "AcceptTrackedChanges"
        edit.select_revisions(author=author)
        package = Package(edit.original)
        chosen = [r for r in revisions(package) if author in ("", r.author)]
        count, left = settle(package, chosen, accept, whose=author)
        edit.plan_review(package, left)
        stays = not_settled(left, other_changes(package, author))
        return {
            "accepted" if accept else "rejected": count,
            "scope": "by_author" if author else "all",
            **({"not_settled": stays} if stays else {}),
            **self._save_edit(edit),
        }

    @locked_by_path
    def read_docx_review(self, path: str) -> dict[str, object]:
        file_path = self._check_readable(path)
        return {"path": self._scope.relative(file_path), **read_review(file_path.read_bytes())}

    @locked_by_path
    def edit_docx_review(
        self, path: str, operations: list[dict[str, Any]], author: str = "Coscribe"
    ) -> dict[str, object]:
        file_path = self._check_editable(path)
        edit = WordEdit(file_path, "EditDocumentReview")
        edit.select_revisions(operations=operations)
        package, done, left = edit_review(edit.original, operations, author)
        edit.plan_review(package, left)
        every = any(op.get("op") in ("accept_all", "reject_all") for op in operations)
        stays = not_settled(left, other_changes(package)) if every else []
        review = read_review(package.to_bytes())
        result = edit.commit(edit.files)
        check: dict[str, Any] = {}
        preview_path, preview_skipped_reason = render_thumbnail(file_path, self._state_dir, check)
        return {
            "path": self._scope.relative(file_path),
            **result,
            "done": done,
            **({"not_settled": stays} if stays else {}),
            "changes_left": len(review["changes"]),
            "open_comments": sum(1 for c in review["comments"] if not c["done"]),
            "preview_path": preview_path,
            "preview_skipped_reason": preview_skipped_reason,
            "page_check": checked_pages(check, preview_skipped_reason),
        }
