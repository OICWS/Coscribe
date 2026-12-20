# Prevent untranslated interface text from growing (partly shipped)

Why: Switching to Simplified Chinese should still work as the interface changes.

## Shipped
- The quality check measures literal JSX copy by source file, including text in accessible names, titles and placeholders.
- The main-screen smoke test exercises navigation in Chinese and restores English after the test.

## Not verified
- The initial counts are provisional until all rollout branches are combined.

## Follow-ups
- After 4a–4g in #1701, tighten the counts on the combined tree before integration. Keep the preview suffix until rollout is complete and track documentation labels separately.
