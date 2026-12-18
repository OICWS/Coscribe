# Show the outcome of writes in conversation rows (shipped)

A write that failed used the same past-tense label as a successful write.
A denied approval could also appear to have written the file.

## Shipped

A denied approval says “Write denied for” and a tool error says “Failed to write”.
Successful writes still say “Wrote”. A collapsed group with unsuccessful writes
uses “Tried to write” because its count includes all attempted paths. The existing
error flag and approval status drive the wording.

## Not verified

The screenshots use sample history. The full browser suite runs in CI.
