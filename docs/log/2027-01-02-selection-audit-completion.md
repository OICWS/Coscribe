# Check that a test selection audit round finished (shipped)

A missing report or an interrupted run could leave the nightly selection audit
with no failures to compare and a successful exit.

## Shipped
- Check pytest's exit status, controller completion counts and JUnit outcomes
  before comparing failed files with the selection. Completed runs with
  injected failures still use the original comparison.
- Show elapsed time per round and pytest run, with periodic aggregate progress.
  Keep the original picks, workers and job limit.

## Not verified
- The cause of the cancelled nightly run and the timing of a full hosted audit.
