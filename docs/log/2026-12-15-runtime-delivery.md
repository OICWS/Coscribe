# Record the runtime stages and remaining LangGraph imports (#1384)

## Shipped

Record the six merged PRs for stages 2–4 and the exact scope of the independent PDF path. The issue and runtime guide now distinguish these milestones from the pending Windows comparison.

## Checked

Checked each merged change against the six linked test files and the successful clean #1469 job. A Python AST count and a tracked-source search both found 25 application files with direct LangGraph imports. Checked links and the issue update.

## Not verified

No new execution of the runtime or Windows comparison. This count excludes indirect dependencies.

## Follow-ups

Run the Python owner comparison and obtain criteria confirmation before any Rust trial.
