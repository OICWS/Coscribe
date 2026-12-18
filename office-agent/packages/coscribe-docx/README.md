# coscribe-docx

Compare two Word packages in memory with Python 3.11.5 or later and lxml.
No Office process, app, transport or writer is required.

```python
from coscribe_docx import Target, compare

report = compare(original_bytes, edited_bytes, [Target(paragraph_id="00000002")])
print(report.requested, report.collateral, report.unverified)
```

A text target selects a paragraph by original ID or by an exact, unique original
anchor such as `Target(anchor="Quarterly report")`. An empty scope protects all
modeled fields. The report lists unchanged targets separately. Run markup,
paragraph formatting, section bindings, referenced headers and footers, styles
and numbering stay protected. A changed or ambiguous identity cannot grant scope.
A reported text change alone does not establish that the replacement is correct.

The app and preservation scorer use `compare_fields` for the two field maps.
Shared definitions are expanded only when the corresponding part differs.
The app uses `body_fields` to capture its plan and `differences` with that bound
scope. Only the writer can check the planned values and publish a file.
