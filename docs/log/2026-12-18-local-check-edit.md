# Compare local Office edits through MCP (shipped)

An agent using its own editing tools can now check which fields changed before it delivers a file.

## Shipped

The local stdio server compares two XLSX, PPTX or DOCX files against a list of original targets. The receipt includes both hashes, unchanged targets and separate lists of requested changes, allowed consequences, collateral changes and unverified checks. A comparison can report collateral and uncertainty together. HTTP exposes the same tools as before.

The wheel tests use the same pairs as the public engines and check that both files stay byte-identical. No package has been published.

## Not verified

Live Office rendering and recalculation are outside the comparison. Windows wheel tests run in CI.

## Follow-ups

The receipt guide and measured results belong to step 5 of #1275.
