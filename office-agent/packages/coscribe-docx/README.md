# coscribe-docx

Inspect and compare Word packages in memory with Python 3.11.5 or later and lxml.
No Office process, app, transport or writer is required.

```python
from coscribe_docx import Target, compare, inspect_document

page = inspect_document(original_bytes, limit=50)
for item in page.paragraphs:
    print(item.paragraph, item.place, item.paragraph_id, item.text, item.reason)

report = compare(original_bytes, edited_bytes, [Target(paragraph_id="00000002")])
print(report.requested, report.collateral, report.unverified)
```

An inspection lists body paragraphs, including each table cell's paragraphs and
the paragraphs in text boxes. The paragraph number is the one used in the
comparison. The location counts tables, grid columns and rows from one. A
merged cell appears at its start. Headers, footers and notes stay outside
this list. The revision is the SHA-256 digest of the complete file.
Inspection and comparison follow the package's main document relationship,
even when the body has a different filename. Changing that relationship to
another part invalidates the comparison.

Use `next_offset` for the next page until it is `None`. Start over when the
revision changes. Each page holds at most 100 paragraphs and 32,000 characters
of original text. Oversize paragraphs have no text and carry a reason, so no
truncated text can be mistaken for a complete anchor. Check both the document
and the paragraph for refusals.

A text target selects a paragraph by unique original ID or by an exact,
unique, nonblank original anchor such as `Target(anchor="Quarterly report")`. An anchor spells a tab as `\t`, a line
break, page break or column break as `\n` and Word's nonbreaking hyphen as
`\u2011`. A discretionary soft hyphen element adds no character to the anchor.
An empty scope protects the whole package. The report lists unchanged targets separately. Run markup,
paragraph formatting, section bindings, referenced headers and footers, styles
and numbering stay protected. A changed or ambiguous identity cannot grant scope.
A reported text change alone does not establish that the replacement is correct.

Settings, properties and parts without a field of their own are compared by content and
reported by name, such as `setting trackRevisions` or `word/theme/theme1.xml`. Editing-session
IDs, proofing state and the counts Word writes on each save are not compared.
`untyped` tells these fields from the others, and `unlinked` finds leftover parts that nothing
in the document points to. A bookmark that lost one of its ends is a `split bookmark`.

`read_paragraph` maps a paragraph: every character a reader sees, the element and offset that
hold it, and what stands between the characters. The app places and checks its text edits with it.
`fields_into` finds the paragraphs that a field from an earlier paragraph reaches (a long quote,
a bibliography).

The app and preservation scorer use `compare_fields` for the two field maps.
Shared definitions are expanded only when the corresponding part differs.
The app uses `body_fields` to capture its plan and `differences` with that bound
scope. Only the writer can check the planned values and publish a file.
