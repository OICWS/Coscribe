# Protect workspace documents in scripts without an edit target (shipped)

RunPython and RunNode previously let an ordinary script replace the document a scoped edit would have checked.

## Shipped

- In Windows isolation, the host holds existing workspace XLSX, PPTX, DOCX and PDF files open for shared reading until the script job ends. This also prevents saves by other programs for that period. If the host cannot secure a file, it refuses to launch.
- New files remain writable. Use a path and scope for Office edits or EditPdf for PDF.
- Outside isolation, the result names existing documents whose bytes changed as unverified. A background handoff reports changes in its log. This comparison cannot identify the writer.

## Not verified

- Live editing in the Windows desktop app. The Windows isolation tests exercise both runners.
