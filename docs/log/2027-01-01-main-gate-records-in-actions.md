# The list of unfinished runs on main is written by GitHub Actions (shipped)

Why: `main_gate.py` wrote its records with the merger's GitHub access, which is refused (403), so
the gate held every merge.

## Shipped
- The `Main gate` workflow writes the records when a run on `main` starts and when it ends, and settles a failure when
  dispatched.
- The merger's call of `main_gate.py` only reads: the records, and each run itself.

## Not verified
- The workflow on GitHub. It starts only from `main`, so its first run is after the merge.

## Follow-ups
- None.
