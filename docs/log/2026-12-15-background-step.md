# Show a background task started in a later turn (#1419)

## Shipped

#1450 froze each earlier turn’s bindings. A later background start updated the live bindings but created no card without TaskList or TaskUpdate. The old snapshot correctly lacked the new link, and there was nowhere else to display it. Place the current card at the background starter when the turn has no card yet. Keep the starter in its tool run and leave earlier snapshots untouched.

## Checked

A new grouping test failed on main with no later card. All 35 targeted Vitest tests, TypeScript build and scoped oxlint passed. Chromium displayed the link under the newer step in both themes and opened the right background task. The Playwright regression also checks the two separate snapshots.

## Not verified

Live providers and the Windows desktop shell.

## Follow-ups

None.
