# Report a stopped Doc move on the next folder read (#1381)

A process can exit after publishing a Doc and its companion but before
retiring the originals. The next Glob of the destination reports the name,
even if the user never repeats the move. Both copies remain available.

The temporary directory identifies the published name by a digest. A listing
only removes an empty matching stage under the folder reservation and with
delete permission. A read-only listing reports the interruption without
consuming it. Unmarked older temporary folders are left alone.

## Checked

The portable process-exit check and the two-volume Windows job share the
same assertions for the warning, cleanup and file contents. Local tests
also exercise busy and nonempty stages. A Linux two-volume run passed.

## Not verified

Windows results are left to the existing Windows CI job.
