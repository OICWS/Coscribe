# Check a PDF edit over local MCP (shipped)

Why: A local client needs to check an editor's PDF output against a limited change such as a footer on one page.

## Shipped

- Pass both read-only inputs and the declared scope to the PDF engine. Return the existing comparison receipt with hashes of the exact bytes checked.
- Cover page content, annotations, form fields, outlines and document properties in the local tool schema. Keep HTTP registration unchanged.

## Not verified

- Pixel rendering and signatures.

## Follow-ups

- None in this adapter.
