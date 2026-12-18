# EditPdf keeps the form in sync with deleted pages (#1609, bug 22)

After a delete, remove widgets exclusive to discarded pages from AcroForm fields, child lists and calculation order. Keep the existing field dictionaries, parents with surviving children and appearance streams.

On 6055cffe the three-page fields.pdf regression still listed DropTwo and DropThree. Now only KeepOne remains and filling a copy survives save and reopen. A split radio group, a fully removed group and a plain linked PDF were checked. Source bytes were unchanged and Poppler rendered each retained first page identically. Windows PDF viewers were not tested.
