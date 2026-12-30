# Describe the background a template example actually uses

BuildPresentation's template read skipped the layout between the slide and its
master. A layout's dark fill was reported as the white master background even
though the compiled deck used the dark fill.

## Shipped
- For each example, read the first explicitly provided background on its slide,
  layout or master. Keep using the existing solid/gradient colour reader.
- An explicit fill with no reportable colour does not inherit another colour.
  The overall template background field and output writer have not changed.

## Not verified
- Native Windows PowerPoint was not tested.

## Follow-ups
- None.
