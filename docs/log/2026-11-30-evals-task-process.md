# Each benchmark task in a process of its own (shipped)

Why: the agent's memory grows by about 1 GB a task and is not given back while the run lasts.
A 34-task OfficeVal pass at `--jobs 2` was killed for memory after 15 tasks (13.9 GB), so
every full pass had to be cut into batches by hand.

## Shipped
- `evals.external` runs each task as a child (`python -m evals.external ... --tasks <id>
  --child`) that prints its row as its last line. The parent keeps `--jobs` children at a time
  and writes `summary.json` as before; a child that dies becomes an error row and the run goes
  on.

## Checked
- Test: a child's row is read from its last line, its arguments are the run's own with one
  task, and a child that exits 137 is an error row while the other task still scores.
- Live: 32 tasks over five models in one sequence, no process over 0.3 GB in the parent, no
  task lost to memory (before: killed after 15).

## Not verified
- Windows: the test's stand-in interpreter is a shell script, so it is skipped there.
