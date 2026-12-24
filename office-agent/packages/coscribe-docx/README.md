# coscribe-docx

Compare two Word packages in memory with Python 3.11.5 or later and lxml.
No Office process, app, transport or writer is required.

```python
from coscribe_docx import Target, compare

report = compare(original_bytes, edited_bytes, [Target(paragraph_id="00000002")])
print(report.requested, report.collateral, report.unverified)
```

A text target selects a paragraph by original ID or by an exact, unique original
anchor such as `Target(anchor="Quarterly report")`. An anchor spells a tab as `\t`, a line
break as `\n` and Word's own hyphen as `\u2011`. An empty scope protects the
whole package. The report lists unchanged targets separately. Run markup,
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
