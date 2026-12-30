# [docs] Reconcile document lifecycle stages with merged recovery tests (#1381)

## Shipped

Update the stage table and remaining writers against fe8427c3. Separate individual record replacement from restart recovery of grouped edits, moves and removals.

## Checked

Matched the merged changes in #1471, #1479, #1480, #1481, #1487, #1491 and #1493 to their tests. Checked the design and trash call order, resolved local document links and ran git diff --check.

## Not verified

No new platform tests or production changes. The evidence describes the merged test cases.
