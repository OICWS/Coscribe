# Refuse a dashboard dataset creation when the name is taken (shipped)

A new dataset had no digest for the check in #1511. A second writer could
claim the name after the file tool checked it and lose its file at publication.

## Shipped

The file tool carries the distinction between a missing dataset and an empty one
through staging. For a new dataset the final rename on Windows or hard link on
POSIX fails if the name exists. The tool removes its draft and reports a conflict.
The regression checks the other writer's bytes and cleanup.

## Not verified

Native Windows execution is covered by CI. A POSIX volume without hard links
cannot use this operation and reports an error without replacing the target.
