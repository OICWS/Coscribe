# Find a component's contract and runnable checks (shipped)

Why: Looking up the Slides editor or the desktop window returned a single file with no tests.
The standalone engine and adapter were missing from the map.

## Shipped
- `components.toml` supplies package guides, consumer examples and focused checks. The map
  and `scripts/slice.py` share the same lookup. A child can use the enclosing card without
  changing the freshness gate. Generated CODEOWNERS now includes the two standalone packages.
- Start at `office-agent/frontend/src/components/slides/SlideEditor.tsx` or
  `office-agent/packages/coscribe-pdf/src/coscribe_pdf/text.py`. The former lists five browser
  specs (25 cases passed). The latter includes the adapter's checks. Shifting physical page
  numbers by one in a disposable copy failed one engine test and both MCP transports.
  Restoring the engine passed all four cases.
- On `8aa2e3e6` we compared 522 frontend and 29 desktop TypeScript paths (excluding `.test.`)
  and eight package Python sources. All now find a guide. 155 frontend paths list specific
  tests. The other 367 get a gap and a broader fallback. Type imports are leads for review.
  The original feature import counts and all 2,369 local import resolutions were unchanged.
- The review pack can load the same map by file path without a configured PYTHONPATH.

## Not verified
- The Windows Electron smoke command in a real desktop session. The desktop typecheck passed.
- Indirect or runtime consumers. This command supplies examples and leaves CI selection intact.

## Follow-ups
- Continue measuring missing and misleading matches separately under #1378 and #1393.
