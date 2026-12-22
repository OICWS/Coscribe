# Match in-chat chart axes to saved Excel percentage scales (shipped)

Why: A literal percent sign after 20 could turn the chart axis into 2,000%;
a multi-section fractional percentage could instead show 0.2 with no unit.

## Shipped
- Read the applicable positive, negative or zero number-format section.
  Distinguish a scaling percent from a quoted or escaped percent suffix.
  Stored values remain unchanged; whole percentage points get a percent
  unit without multiplying axis ticks.
- Refuse contradictory scales, ambiguous conditional percent formats and
  adding percentages together into an “Other” category.

## Not verified
- Native Windows Excel; this change affects the in-chat chart payload only.

## Follow-ups
- None.
