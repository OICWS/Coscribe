# Report hung Windows tests and fail the shard (shipped)

Why: [Windows run 1779](https://github.com/OICWS/Coscribe/actions/runs/50350311919/job/155325797345) stopped showing progress at 95% for nearly 29 minutes. Cancellation left no JUnit report identifying a test.

## Shipped

- In `.github/workflows/windows.yml`, pytest dumps the worker's Python thread stacks and exits that worker after 180 seconds on one test, including setup and teardown. xdist reports the interrupted test as a failure and can finish the remaining work.
- Each shard has a 25-minute limit, down from 60, to bound hangs outside test execution. The last successful full nightly's longer shard took 19m51s. Selection, worker count and the required `pytest` check are unchanged.

## Not verified

- The original blocked test could not be identified from the interleaved progress dots or the font-only artifact. The controlled timeout probe ran on Linux.

## Follow-ups

- Use the worker traceback and test ID to investigate any recurrence under #1587.
