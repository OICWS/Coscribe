# Report a partial PDF search even when the first omitted page is blank

Grep searches the first 2,000 pages of a PDF. Its probe for a later page used to disappear if
page 2,001 had no extractable text. A no-match result could then look complete even when the
matching text was on page 2,002. The marker now records the physical page, not its first line.
No extra pages are searched, and result pagination is unchanged.

Author check: two synthetic 2,002-page PDFs each contain the query only on page 2,002, as
confirmed with Poppler. Both now return no match and name the file as partly searched, whether
page 2,001 is blank or contains text. A match on page 2,000 is still returned. A PDF ending at
the limit is still fully searched. The source files are unchanged.
