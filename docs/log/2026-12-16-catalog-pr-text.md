# Generate a complete description for catalog refresh pull requests (#1378)

## Shipped

The refresh workflow assembled a summary without the six required sections. The catalog script now writes the full description for both creation and update. It explains the scheduled refresh, lists the comparison and calls out provider checks that did not run. The PR text rules are unchanged.

## Checked

Fails before: the original #1478 description failed all six required sections. The regression test runs the update command with fixture data and checks its output with the same pr_format entry point as signature-lines. All 28 format and catalog tests and the backend fast checks passed.

I manually ran the generator on the two catalog snapshots from #1478 and updated its description only. The summary matched exactly and [signature-lines passed on #1478](https://github.com/OICWS/Coscribe/actions/runs/49718087674/job/153154650629).

## Not verified

The next scheduled run has not occurred. I did not push to the catalog branch or trigger the unrelated web search issue step.

## Follow-ups

None.
