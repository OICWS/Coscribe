# Word section edits respect a template's outline (shipped)

Why: deleting or moving a section could include the next chapter when its heading
used direct formatting or a custom paragraph style. Inserting after the section
could put the new content in the next chapter.

## Shipped
- Section boundaries use the paragraph's outline, including inherited styles and
  explicit body text. A same-level or higher heading inside a content control
  cannot be used as a body-level boundary; a section edit that would cross it
  stops before saving, as does an ambiguous outline.

## Not verified
- Native Word on Windows.
