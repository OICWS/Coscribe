# Keep Excel chart placements distinct during cell edits

The shared XLSX comparison now checks each drawing anchor's kind, position,
offsets and extent or end marker together with its resolved chart and series.
Charts sharing a cell label are ordered by geometry, so renumbering their
parts preserves the comparison. A chart edit that names an ambiguous cell
still fails. No chart checks are waived on cell writes.

Verified both Bug 18 workbooks through WriteCells and staged changes to
coordinates, extents and bindings. Desktop Excel was not exercised.
