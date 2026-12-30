# Run reading-list checks for both documentation and code changes (shipped)

Why: The card and test changes in #1648 put the docx reading list over its file budget. The PR missed the failing check because a file scan leaves no Python import edge.

## Shipped

- `scripts/ci_scope.py` includes the slice checks in `DOCS_TESTS`, which also feeds `ALWAYS`. Regression tests cover card-only and component map changes through `--tests`, plus edits to a test and the slice script.
- Documentation checks also cover component map consistency, living document freshness, the document map, contributor area names and score cards.
- Selected runs check the LangGraph import boundary, selection audit candidates and direct LibreOffice calls across the test tree. The LibreOffice scan has its own file so the ordinary process tests remain eligible for mutation testing.

## Not verified

- The independent docx card fix. The documentation checks reproduce the existing failure on the #1648 merge.

## Follow-ups

- Confirm the docx reading list is back within budget on the separate main fix.
