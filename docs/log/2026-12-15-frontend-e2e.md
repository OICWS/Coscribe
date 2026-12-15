# Run Playwright on frontend and server changes (#1378)

## Shipped

The old filter missed #1450 because it changed UI source without touching a spec. Run the existing job for frontend source and the web, conversation, workflow and Office tool paths exercised by the specs. The merger checks the current head. No new required check.

## Checked

The old filter missed a frontend-only edit. The regression test checks recursive PR paths and the unconditional Playwright job. All 21 governance tests and Ruff passed.

**Added CI minutes per PR** with one newly covered head are about 13 Linux runner minutes. Recent full job durations including setup were [10m59s](https://github.com/OICWS/Coscribe/actions/runs/49560027655/job/152596894305) (#1472), 13m53s (#1454), 12m18s (#1447) and 14m09s (#1444). Median 13m06s, including three runs with the #1450 failure. Each subsequent completed head costs another job. Superseded PR runs cancel. Already covered changes add zero jobs.

## Not verified

A live source-only PR after merge and actual billing. This PR also matches the workflow file path.

## Follow-ups

None.
