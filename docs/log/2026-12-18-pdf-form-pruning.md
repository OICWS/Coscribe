# EditPdf keeps the form in sync with deleted pages (#1609, bug 22)

After a delete, remove widgets exclusive to discarded pages from AcroForm fields, child lists and calculation order. Keep the existing field dictionaries, parents with surviving children and appearance streams.

On 6055cffe the three-page fields.pdf regression still listed DropTwo and DropThree. Now only KeepOne remains and filling a copy survives save and reopen. A split radio group, a fully removed group and a plain linked PDF were checked. Source bytes were unchanged and Poppler rendered each retained first page identically. Windows PDF viewers were not tested.

Follow-up on f8a1ddd: indexed radio buttons kept stale export options and mixed XFA deletes silently left a second field tree. Keep /Opt in widget order, reindex appearance states and map removed values and defaults to Off independently. Reject XFA page deletion before publishing. The public blank 2026 W-4 previously retained 19 PDF widgets and 48 XFA definitions. The refusal now preserves source and destination bytes. This checks file structure, not Acrobat rendering.
