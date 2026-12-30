# Do not call a page with a visible PDF form control empty (shipped)

Why: `CheckDocument` recommended deleting a page containing a filled form if its only visible content came from the field's widget appearance (bug 81 in #1609).

## Shipped
- Before marking a page empty, the layout check looks for on-screen form widgets intersecting the visible page. Hidden, no-view, zero-sized and off-page controls do not mask genuinely empty pages. The PDF is not changed.

## Not verified
- Windows desktop readers and other kinds of annotation.

## Follow-ups
- None for this form-widget check.
