# Cloud sessions' description footer is removed by CI (shipped)

Why: the GitHub integration of cloud coding sessions appends a footer (a rule, a "Generated
with" line and a session link) to every pull request and issue description it writes, and adds
it again on each write. `signature-lines` failed until the maintainer deleted it by hand.

## Shipped
- `office-agent/scripts/strip_footer.py`: removes only trailing footer lines (stacked ones
  too, CRLF bodies kept), and writes the description back only when it changed.
- `pr-text.yml`, `signature-lines`: runs it first with `pull-requests: write` (that job only),
  then checks the title and description read again from the API, not from the event. The
  edit is made with `GITHUB_TOKEN`, whose events start no run, so it cannot loop.
- `strip-footer.yml`: the same for issues, on opened and edited.

## Not verified
- On an issue: the `issues` workflow runs from `main`, so only after merge.
- A fork's pull request: its token cannot write; the step warns and the check fails as before.
