# Verify Word paragraph edits before replacement (shipped)

Editing a paragraph could change an appendix's inherited header without changing
the words a reader would see. Comparing the paragraph text alone misses that
change and alterations to numbering or shared styles.

## Shipped

InsertDocumentText, DeleteDocumentText, ReplaceDocumentText, Edit and MultiEdit
bind the selected paragraphs before publication. The Word engine compares the
original package with the staged bytes. It checks body structure and paragraphs,
sections, header and footer references and content, styles and list definitions.
An unexpected change stops publication and names the affected field.

The receipt lists changed paragraphs and separates automatically generated
paragraph IDs. SingleFileCommit checks the original revision and confirms the
published bytes (0084). On a local three-section fixture, replacing a word took
31.8 ms before and 24.3 ms after, medians of five calls after a warm-up. These
short timings vary with machine load.

## Not verified

Desktop Word rendering and arbitrary OOXML extensions. This comparison covers
paragraph edits only. Whole-document writes, structure, media and review
operations retain their existing save paths.
