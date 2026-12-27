# The chart inspector edits axis titles that the native exporter already reads (shipped)

Why: a chart using a supported axis-title alias could show a blank field, then ignore a new title during PPTX compilation.

## Shipped
- Resolve the same aliases in the same order as native export. Edits update the effective title, including its text styling; clearing it no longer reveals a lower-priority old title.
- Keep the other axis, chart series and data unchanged. The chart labels and layout are outside this fix.
- Regression controls cover root aliases, styled x/y fallback titles and a title map using camel-case keys.

## Not verified
- Native Windows PowerPoint and a full deck save/reopen from the running editor.

## Follow-ups
- None.
