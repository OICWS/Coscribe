# coscribe-docx

Inspect existing Word documents, edit verified copies and compare packages
with Python 3.11.5 or later. The wheel includes the run editor and Word schema.
It needs lxml and Pillow and runs without the app, an Office process or MCP.

## Inspect and compare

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

## Edit a new copy

Both the original and proposed main document XML must pass the Word schema.
An existing format error stops a copy edit and the refusal identifies the
source. Inspection remains available. Registered app edits keep their
existing policy for faults that were already present.

Use the paragraph number returned by inspection, even for repeated text or
a cell inside a nested table. Send the complete original text of the
paragraph and the complete replacement.

```python
from pathlib import Path
from coscribe_docx import ParagraphReplacement, edit_copy, inspect_file

source = Path("quote.docx")
page = inspect_file(source)
item = page.paragraphs[0]
if page.reason or item.reason or item.text != "Estimate £120":
    raise ValueError("Inspect the estimate before editing it.")
change = ParagraphReplacement(item.paragraph, item.text, "Estimate £125")
result = edit_copy(source, Path("quote-revised.docx"), page.revision, [change])
print(result.revision, result.changed_members, result.receipt)
```

Every target in the batch must exist in the inspected revision. The writer
rejects duplicate targets, empty original text and unchanged requests. A
batch holds up to 100 replacements, with 32,000 characters each for the
combined originals and the combined replacements. The trimmed difference
must fit the bounded character comparison. Use a smaller edit if it does not.

The copy keeps other package parts byte for byte. The writer reads the
saved text and run formatting back, compares the package against the plan
and validates the Word XML. It checks the source again before exclusive
publication. A stale revision requires a new inspection. A protected file,
pending revision in the target, field, control or ambiguous formatting
can prevent an edit. Use a fresh `.docx` name in an existing directory.
A refusal never authorizes replacing the source.

`edit_document` performs the same checks on bytes and returns the candidate
in `result.data`. A path-based caller should use `edit_copy` for the source
recheck and exclusive write. The app supplies its own file reservations and
publisher under the current grants.

## Fill a native form

Inspect fields in the main document body, including tables. Each field
has a place such as `f1`, its name, paragraph and location, the current
value, and any reason the copy writer cannot fill it. A check box uses a
boolean. Text includes the displayed prompt and any spaces. A list shows
the choices it offers.

```python
from pathlib import Path
from coscribe_docx import FormAnswer, fill_copy, inspect_form_file

path = Path("registration.docx")
page = inspect_form_file(path)
contact = page.fields[0]
if page.reason or contact.reason or contact.name != "Contact" or contact.value is not False:
    raise ValueError("Check the original Contact box.")
op = FormAnswer(contact.name, contact.value, True, contact.place)
target = Path("contact-yes.docx")
result = fill_copy(path, target, page.revision, [op])
saved = inspect_form_file(target)
assert saved.revision == result.revision and saved.fields[0].value is True
```

- Use `next_offset` to read further pages at the same revision. A page
  holds at most 100 fields and 32,000 characters of names, choices and
  values. A field with an oversized anchor cannot be filled.
- Prefer the inspected name and place together. A name alone has to be
  unique. Pass the empty name and inspected place for an unnamed field.
  Include the exact original answer for every operation. Supply up to
  100 distinct answers and 32,000 characters across the request.
- Use true or false for a check box, the exact displayed choice for a list,
  a YYYY-MM-DD date for a date control or text for a text field. A field's
  format may affect its displayed answer. Check the result after filling.
- A legacy date field keeps only the displayed text. Its format must
  identify the complete date, including a four-digit year. For example,
  `d/M/yyyy` works. A year alone or a date like `2027113` in the format
  `yyyyMd` cannot identify a single day.
- For a legacy number use digits 0–9 and a decimal point, with optional
  thousands commas. Include `%` only for a percent format, where it is
  required. A result that needs rounding or exceeds the field's length
  after formatting stops the batch.
- The copy writer supports simple content controls with a single answer
  run and legacy form fields. It preserves Word's `w15:color` and
  `w15:appearance` settings. Unknown control properties still stop the fill.
  A locked, disabled or data-bound field is refused by name.
  Complex formatting, calculated fields, pending revisions
  at the target and alternate representations can also stop the batch.
  Headers, notes, ordinary blank lines and unmarked cells are outside
  the form copy API. Registered app fills keep their existing behavior.
- `inspect_form` and `fill_form` take bytes. The writer checks both the
  displayed and stored answers, including check marks, list selections and
  dates. It checks the rest of the XML and all other parts for collateral
  changes before publication under the paragraph copy rules.

## Shared Word code

`read_paragraph` maps each character a reader sees, the element and offset that
hold it, and what stands between the characters. The app places and checks its text edits with it.
`fields_into` finds the paragraphs that a field from an earlier paragraph reaches (a long quote,
a bibliography).

The app and preservation scorer use `compare_fields` for the two field maps.
Shared definitions are expanded only when the corresponding part differs.
The app uses `body_fields` to capture its plan and `differences` with that bound
scope. Only the writer can check the planned values and publish a file.

The app's existing Edit and MultiEdit use `coscribe_docx.text_edits`.
The same package locates tracked edits and checks saved runs, including
what accepting or rejecting a revision would leave behind. The app owns
review identity, previews, file history and publication.

Build this package from the workspace or its source distribution. The build
hook includes the existing vendored run editor as `coscribe_docx_tracks`
with its license and notice, and the schema validator with its schema notice.
The app wheel excludes the original vendor directory. No installed engine
imports the app or another format engine.
