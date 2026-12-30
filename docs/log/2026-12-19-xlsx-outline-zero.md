# Excel cell edits tolerate an omitted default column outline (shipped)

WriteCells refused a cell edit when saving removed an explicit zero column outline.

## Shipped

- The shared layout comparison treats only an explicit zero column outline as
  absent. A nonzero outline, default row height, custom height flag and individual
  row heights remain protected.

## Not verified

- Desktop Excel rendering. The regression exercises WriteCells and reopens both outputs.

## Follow-ups

- None.
