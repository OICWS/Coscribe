# Doc history mutation selects its tests (shipped)

Why: The mutation selector excluded the Doc file tests as whole-tree tests.

## Shipped

- Select the Doc file tests through their import graph, including for changes to the history module.

## Not verified

- A full mutmut run in GitHub Actions.

## Follow-ups

- None.
