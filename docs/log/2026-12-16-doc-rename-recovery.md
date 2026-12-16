# Recover a Doc rename interrupted before registry confirmation (#1381)

## Shipped

A same-folder rename of a registered Doc with companions now records the two names, staged and original identities, hashes and backup locations in private state. Reopening the registry checks the entire group before using the registered name to finish recovery. Changed files retain the evidence and produce a warning. The artifact menu and MoveFile share the binding.

## Checked

Before the fix both simulated process exits left the wrong files behind and a subsequent external edit went undetected. The new tests exit after companion installation and immediately before registry publication. They compare both names, the registered ID, exact bytes and the image resolved through the original reference. 57 related tests and backend fast checks passed. Median of seven local renames of a Doc with a 64 KiB image on tmpfs was 2.17 ms on main and 3.13 ms with this change. The extra 0.96 ms buys a durable intent and verification on a rename. Ordinary edits bypass this path.

## Not verified

Power loss, concurrent independent application processes, overwrite and cross-directory moves. External changes require manual review.

## Follow-ups

None.
