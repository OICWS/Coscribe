# Keep Excel loss warnings with the workbook that produced them

A concurrent read of a plain workbook could receive another workbook’s sparkline warning. A table-heading edit could then produce a guarded copy missing the sparkline. The original stayed intact.

## Shipped

Overlapping Excel parsers collect their own loss warnings. Where Python shares warning state between threads, a temporary handler routes warnings to the active parser and forwards other threads’ warnings to the prior handler. A short lock protects handler setup and teardown. Parsing stays concurrent. The existing guarded save still decides when to copy the file and which self-contained extensions it can restore.

## Checked

Synthetic registered Read and WriteCells calls overlapped on different files. Reopening the guarded copy showed the new table heading and the original sparkline range and location. Both source files retained their bytes. Separate controls covered nested reads and a failed open.

## Not verified

Rendering in desktop Excel.

## Follow-ups

Use the same warning capture when integrating the separate single-pass Excel reader.
