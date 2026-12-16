# Check a locked Doc overwrite across Windows volumes (#1381)

## Shipped

The existing real Windows job now moves a Doc between distinct device IDs. The test opens the existing destination without delete sharing and authorizes an overwrite. It verifies the denial names that destination, compares both bodies, images, history and comments byte for byte, releases the handle and repeats the same move successfully. No production change.

## Checked

Ruff passed. Linux collected and skipped this Windows-only case. The existing Windows job runs this file with skips treated as failures.

Fails before: This is a test-only addition for a real sharing violation. Earlier coverage simulated a locked file or a cross-volume failure separately.

## Not verified

Desktop Office, network shares and power loss.

## Follow-ups

None.
