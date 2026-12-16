# Bind slide card edits to stable object IDs and the base revision (#1359)

## Shipped

The card used a slide revision but identified individual shapes and text by position. Keep authored IDs, derive missing ones on read without writing, and persist them on the first accepted edit. A copy gets fresh IDs, including nested objects. Check the revision and IDs under the deck lock, requiring explicit removals. Ambiguous or unsupported objects remain read-only.

## Checked

Fails before: the four new web cases found no object identity on main. Five targeted web cases passed after the fix, including move, deletion, restyle, unknown ID and normal editing. The stale requests returned 409 with unchanged file bytes and modification times. Undo restored the source. TypeScript, 16 section tests, backend fast checks and a local Chromium edit passed.

Cost check on one small section in Linux temporary storage, median of three warm runs without and with binding. Reading took 7.06 and 7.43 ms. Saving took 44.98 and 35.74 ms. This sample cannot establish a speed improvement.

## Not verified

Native PowerPoint and concurrent desktop edits on Windows were not exercised.

## Follow-ups

None.
