# Recover Doc history when a save cannot roll back (#1381)

## Shipped

A failure after publishing history could leave a draft in the index even though the old body and picture were still current. The pending receipt now keeps the prior index. On reopen or retry the editor restores it only when the original body and attempted index still match. A failed save gives instructions for checking access or freeing disk space and retrying the draft.

## Checked

Injected ENOSPC during staging and denied both body replacement and index rollback. Main gave a generic read error and retained an incorrect history entry after reopening. Both cases now preserve the previous body, original image and exact history, then permit a retry with the new image. 41 related tests and backend fast checks passed. Seven warm saves with a 64 KiB image on tmpfs had a median of 2.36 ms on main and 2.17 ms here. This small sample is a cost check only.

## Not verified

Hardware disk exhaustion, power loss and remote filesystems. Uploaded pictures keep their own immutable names.

## Follow-ups

None.
