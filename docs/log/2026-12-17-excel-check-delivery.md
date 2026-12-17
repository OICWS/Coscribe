# Final Excel checks and delivery (#1538, milestone 3)

## Shipped

The candidate returns CheckDocument results with a final WriteCells or EditSpreadsheet
call. SendUserFile checks the digest again for a checked workbook. An intervening save
requires another check. Explicit CheckDocument and non-final edits remain available.

On 15 OpenCode Go runs, the median fell from nine calls to eight. All 180 checks and
1,047 preservation units passed. Total time rose from 800.3 to 821.6 seconds.
Bundling the skill with Read was dropped after a number-format regression.

## Not verified

The 777.84-second gate was missed. The Verified dev-20 comparison did not run.

## Follow-ups

The planner decides whether the reduction in calls warrants the time tradeoff.
