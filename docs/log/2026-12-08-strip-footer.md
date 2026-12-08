# Cloud sessions' generated header and footer are removed by CI (shipped)

Why: the GitHub integration of cloud coding sessions ends every description, comment and review
it writes with a footer (a rule, a "Generated with/by" line, sometimes a session link), and adds
it again on each write; a description also starts with the projects' attribution comment and
"Requested by" line. `signature-lines` failed until the maintainer deleted the footer by hand,
and the maintainer keeps neither.

## Shipped
- `office-agent/scripts/strip_footer.py`: removes only those exact lines, the footer at the end
  (stacked ones too) and the header at the start; CRLF text from browser edits is kept. It reads
  the text again just before writing and writes only when it changed.
- `pr-text.yml`, `signature-lines`: runs it first with `pull-requests: write` (that job only),
  then checks the title and description read again from the API, not from the event. The
  edit is made with `GITHUB_TOKEN`, whose events start no run, so it cannot loop.
- `strip-footer.yml`: the same for issues, issue and review comments, and reviews; not for
  bots. Both workflows run one cleanup at a time per text.

## Not verified
- Issues and issue comments: those workflows run from `main`, so only after merge.
- A fork's pull request: its token cannot write; the step warns and the check fails as before.

## Follow-ups
- Without the header, the projects feature may no longer link a pull request to its thread.
