# Verify Excel edits before replacement (shipped)

A workbook can keep its parts while unrelated cells, rules or dimensions change.
An edit could also replace a good file before calculation failed.

## Shipped

Excel tools compare the original with the recalculated candidate. The receipt
separates requested changes from derived results and chart caches. Collateral
changes and unverified results stop replacement. The existing feature guard and
single-file commit still control publication. See decision 0084.

On a local 200-row, 10-column numeric workbook, changing B2 took 82.4 ms
median versus 70.9 ms before (five edits after warm-up). Reading the finished
workbook and resolving shared styles costs time but catches changes outside B2.

## Not verified

Desktop Excel rendering and unsupported OOXML extensions.
