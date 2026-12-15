# Recover the losing Doc panel draft after concurrent saves (#1264)

## Shipped

Connect the existing Doc panel save race to private draft persistence in a single regression. The two editors deliberately use the same draft ID in different chats. The current routes already preserve the losing edit.

## Checked

Both targeted Doc tests and Ruff passed. Concurrent saves from one revision returned one 200 and one 409. Reopening the app preserved the winning bytes and restored the losing text and original revision. Reapplying explicitly after reading the new version and expected text changed only that paragraph.

## Not verified

Browser interactions and Slides. This test exercises the panel HTTP contract through a real app restart.

## Follow-ups

None.
