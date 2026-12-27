# Report every PDF change the comparison does not model, and keep named links (shipped)

Why: the probe of batch 43 A1 found 35 of 139 PDF changes unreported, and an inserted page's named
link could jump to an unrelated page (Bug 79 in #1609).

## Shipped
- `coscribe_pdf.compare` covers every key of the document and of a page: attachments, the action a
  file runs when it opens, tags, language, viewer settings, transitions and encryption (decision
  0090). 3 unreported changes are left, all without meaning.
- A named link on an inserted page is pointed at its own document's page, with its view. If that
  page is left out and the name belongs to another page of the destination, the insertion is refused.
- Two spellings of one number (595 and 595.0) are equal. This difference alone made EditPdf refuse
  a title change in 12 of 51 public PDFs.
- The receipt says in `not_kept` that pypdf wrote an encrypted file open. That was silent.

## Checked
- Six edits (title, insert into and from, move, delete, extract) on 51 public PDFs from the pypdf
  and pdf.js test sets, before and after: no new refusal, 12 fewer.

## Not verified
- Bugs 67 (XMP) and 70 (form fields on inserted pages) are refused by #1815 and #1816, not here.
- No saved file was opened in Acrobat.
