# Refuse PDF insertions that would leave form controls unregistered (shipped)

Why: Inserting a fillable order form copied its widget onto the page but not the field registration. A title or text box could remain visible while PDF form tools could no longer list or fill the field (bug 70 in #1609).

## Shipped
- Normal and approved `EditPdf` insertions refuse to publish when a retained inserted page carries a form widget. Existing form pages and inserted pages without form controls are unaffected.

## Not verified
- Windows desktop readers and real scheduled runs.

## Follow-ups
- Registering imported form fields and reconciling duplicate names across PDFs is not supported by this change.
