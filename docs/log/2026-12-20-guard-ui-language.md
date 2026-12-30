# Prevent untranslated interface text from growing (shipped)

Why: Switching to Simplified Chinese should still work as the interface changes.

## Shipped
- The quality check measures literal JSX copy by source file, including text in accessible names, titles and placeholders. After 4a–4g in #1701, its initial baseline is tightened to 33 files and 82 literals on the combined tree.
- The main-screen smoke test exercises navigation in Chinese and restores English after the test.

## Not verified
- This guard does not measure all untranslated text. Native Windows app navigation is not verified here.

## Follow-ups
- Track documentation labels separately.
