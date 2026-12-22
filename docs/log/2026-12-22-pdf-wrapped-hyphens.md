# Keep the hyphen visible in extracted PDF text

When a printed `self-` wrapped to `service portal`, PDFium joined the lines with U+FFFE.
ReadPdf and the MCP reader returned that noncharacter, and Grep missed the page. Return
a hyphen for this specific extraction marker, without joining ordinary lines or guessing
which words should be spelled without a hyphen. The PDF itself is not changed.

Author check: Poppler and pypdf independently read the first line as `self-`. After the
change, ReadPdf and MCP returned `self-service portal`, and Grep found both that page and
the single-line control. Two ordinary unhyphenated wraps kept their line breaks.
