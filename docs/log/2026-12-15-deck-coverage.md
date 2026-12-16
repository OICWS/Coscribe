# Check unchanged PowerPoint slides across both edit paths (#1359)

## Shipped

The 30-case matrix edits the middle slide via card services or EditSlideText. It compares slide size and IDs, native shape XML and every part reachable from each untouched slide, including layouts, notes, media, comments and relationships. It also checks sidecar comments and the intended text change. No product code changed.

## Checked

On main the unrestricted matrix gave 18 successful edits and 12 refusals. The CI test now reports 18 passed and 12 expected failures. Eight card refusals check identical package bytes and unchanged inventories first. Four mixed builds check the exact per-page canvas diagnostics. Unexpected errors and any data loss still fail. The CI selector includes tests/test_deck_coverage.py.

Fails before: This test-only matrix records current behavior. The unsupported cases are documented individually below.

## Not verified

PowerPoint desktop rendering, browser interactions and object types outside the fixtures. The 12 listed combinations cannot yet complete the requested edit.

## Follow-ups

| Deck | Route | Canvas | What prevents the edit |
| --- | --- | --- | --- |
| SVG | Card | 960×720 | Conversion accepts only 16:9. |
| SVG | Card | 1600×900 | The rebuilt section would change the other slides' canvas. |
| Mixed SVG/section | Agent and card | 960×720, 1600×900 | The mixed compiler requires 1280×720 deck geometry. Both routes are blocked before editing at each size. |
| Template | Card | 960×720, 1280×720, 1600×900 | The source editor refuses template slides to protect inherited objects. |
| Externally changed | Card | 960×720 | Conversion stops on aspect ratio before rebuild. |
| Externally changed | Card | 1280×720, 1600×900 | Rebuilding would discard the peer's table and native comment. |
