# Codex's review passes the independent-review check (shipped)

Why: `PR text / independent-review` passed only on a linked GitHub review, but Codex's GitHub
integration submits one only when it has findings. When it finds nothing it reacts with a
thumbs-up and comments, so sessions kept asking it to "submit a review", which it cannot do, and
extra review sessions were started just to satisfy the check.

## Shipped
- `scripts/pr_gates.py review`: on an invariant path, the check also passes when Codex's summary
  comment (from `chatgpt-codex-connector[bot]`, its `codex-review-state` JSON) names the pull
  request's head commit as reviewed, completed, with no unresolved findings; the newest summary
  that names the head decides. Where no summary
  names the head, a "Didn't find any major issues" receipt whose `Reviewed commit` is the head
  counts. A push after the review needs a new `@codex review`. A linked GitHub review still
  passes, as before.
- `.github/workflows/codex-review-rerun.yml`: Codex's comment starts no `pull_request` run, so
  when Codex creates or edits a comment on a pull request, the `independent-review` job of that
  pull request's newest `PR text` run for its head commit runs again, passed or failed, so later
  findings turn it red. A job still running is waited for (up to about 7 minutes), since it may
  have read the comments before Codex's.
- The wait treats a job with a `failure` or `success` conclusion as finished even while the jobs
  API still reports it `in_progress`: on #1303 that API showed a job finished at 11:21:11 as
  `in_progress, failure` nine minutes later, so the rerun gave up and the check stayed red after
  Codex's clean review.
- `office-agent/CLAUDE.md` ("Code review"), the PR template and `docs/start-guide.md` say to ask
  `@codex review` and not to ask it for a submitted review.

## Not verified
- The rerun workflow runs only from `main`'s copy, so it first runs on the pull request after
  this one merges. The comment parsing was checked against the comments on #1288, #1296 and #1297.

## Follow-ups
- A linked review still passes whatever commit it reviewed; tie it to the head as well if that
  matters.
