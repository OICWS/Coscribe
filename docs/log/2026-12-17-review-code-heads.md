# Codex review of every code PR (shipped)

The merger needs the required check to reflect the review of the commit being merged.

## Shipped

- `PR text / independent-review` uses the base commit's review policy and documentation
  rules. Code, tests, workflows and mixed changes require a clean Codex review of the head.
  Deletions and both paths of a rename count.
- A review link in the description no longer passes the check. Comment `@codex review`
  after each push. The existing rerun workflow picks up the bot's response.

## Not verified

- The new base policy takes effect on PRs based on main after this change lands.

## Follow-ups

- Merge authority and repository settings are unchanged.
