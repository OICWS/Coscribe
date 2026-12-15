# Duplicate and trash under the document reservation (#1381)

## Shipped

The artifact operations reserve the file, parent and owned companions before copying or recycling. A concurrent save reports a revision conflict. A retry sees a whole revision. Failed deck copies remove their own pages. Recycling retains a temporary copy beside the original until the OS accepts all items.

## Checked

31 artifact tests passed including web routes, existing deck and Doc cases, both operations racing a paused save, partial copy failure and failure on the second recycle call. Compared the original files and assets after rollback. Python fast checks passed.

## Not verified

Native recycle bins, process termination during a recycle operation and external applications that bypass the process lock.

## Follow-ups

The OS can still hold an already recycled item after the workspace copy is restored. A failed rollback leaves its recovery directory in place.
