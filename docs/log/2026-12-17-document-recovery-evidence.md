# Document recovery checks after #1503

The [stage table](../document-lifecycle.md#staged-delivery) and
[writer map](../document-entry-points.md#remaining-writers-after-the-four-route-families-in-1381)
now distinguish four merged checks from the remaining Windows Office acceptance run.

## Checked

Read the tests for board undo, interrupted trash, stale dashboard writes and a
cross-volume move stopped after publication. The last test uses two Windows volumes.
None of these checks opens a large document in desktop Office.
