# Keep numeric rows when excluding a code such as 2026-001

Changing an amount from 2 to 3 in a mixed column saved a sum of 4 instead
of 17. The formula excluded the identifier `2026-001`, but the calculator
also dropped the two numeric rows. The edit reported success.

## Changes

The comparison now recognises separated digit groups that cannot form
a conventional numeric date in any field order. For example, both groups
in `2026-001` are wider than a month or day. The existing bounded text
comparison uses the exact spelling in the temporary calculation copy.

A partial date such as `1-2` is ambiguous. A number or date can also have
the same spelling as a text identifier in the compared range, including
one produced by a formula. When the result cannot be verified, affected
edits name the formula cell and leave the original file intact. A valid
cache for an unrelated edit can still be kept.

## Verification

Synthetic registered edits, saved-file reads and explicit recalculation
covered all eight conditional aggregates, direct and joined criteria,
dependents and missing caches. LibreOffice agreed on the corrected sums,
counts, averages and extrema. Tests also cover real dates, decimal filters,
wildcard codes and the earlier alphanumeric case. Saved formula text and
unrelated workbook parts survived the cell edits.

## Not verified

Windows Excel was not run. A timestamp with a space and a bare wildcard
over numbers still differ from LibreOffice exactly as they did before.
