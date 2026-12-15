# Reopening an interrupted Slides panel save (#1359)

The panel builds the candidate privately. Before installing any page it records the deck,
pages directory and backup location, old and new content hashes, unchanged inputs and the
bytes needed to undo the publication. Pictures remain in place. The PPTX is installed last.

On the next open of the owning pages folder, the reader takes the deck and comment locks.
It checks the output, group members, retained inputs and backups before writing. A complete
new group stays. An old output with a partial publication recovers its previous companions.
A mismatch stops the read and reports the backup directory. Keep that directory for repair.

In `office-agent`, run `python -m pytest tests/test_slide_recovery.py`. A separate writer
exits after installing HTML, removing SVG, installing a history snapshot, replacing the
manifest, replacing the cursor, installing the PPTX or deleting the first backup. Retire the intent before cleanup
so a partially removed backup cannot invalidate a finished publication. Reopen checks the panel, source,
package text, manifest, history and cleanup. The controls cover a locked file, a normal
edit and a later external change. This covers process exit during publication. It makes
no guarantee about power loss or simultaneous writers in separate processes.
