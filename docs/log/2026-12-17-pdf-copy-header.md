# Copy a PDF running header onto inserted pages (shipped)

An inserted page could get its number automatically. Copying a header required
the caller to transcribe its text and work out which pages had just gone in.

## Shipped

Include `{"op": "copy_header"}` with the insert operations. A text line in the
top tenth must repeat on at least two original pages and at least half the
original document. The running text copier uses the nearest original that
has the line, including its font and colour. Only surviving inserts are targets.
A document without a matching line gets no header. Existing page numbering
and explicit `running_text` operations remain available.

## Not verified

Scans, graphic-only headers and variable chapter titles. The fixtures use
reportlab and the tests read back the text and its position with pypdf.
