# 0075: Verify shared work from GitHub and the repository

Status: accepted (2026-12-13, maintainer, #1378 revision 2). Builds on 0071.

## Context
A PR could mention the Slides goal and pass the text checks while Development showed
no task. Closing the goal instead would have lost the remaining acceptance work. Several
contributors share a login. The commit author alone cannot identify the task owner.

## Decision
- Anyone can investigate, design and challenge a plan. Give each executable task one
  primary owner. Publish the claim, then check for conflicts before editing. The planner
  resolves competing claims. A label conveys responsibility and grants no permissions.
- Close a scoped task. Explain partial work and small exceptions. Check GitHub's actual
  closing relationships and open children. Leave integrated acceptance to the goal owner.
- Start with a read-only advisory report on PR metadata. Run the same policy locally and in
  CI. Record the revisions and inputs observed. Make unavailable observations visible.
  Use the base policy in CI so a proposed change cannot approve itself.
- Stage discovery of component contracts and consumers, checks on the actual merge candidate,
  and user-scenario verification separately. A short reading list cannot limit test scope.
  Keep today's five-issue limit until a separate change implements the approved accounting.
- Exercise fixtures, a correction and rollback. Observe at least two weeks of real changes
  and measure false positives, missed cases, unknowns, runtime and reviewer effort per rule.
  Require explained results and maintainer approval before making any one rule mandatory.

## Consequences
The authorized merger rechecks live metadata and the current base before acceptance.
A commit check cannot freeze an issue, a review or a label. The report neither changes
GitHub fields nor replaces existing gates or independent review. An unreliable rule can
return to advisory mode on its own. Roles and merge authority remain in docs/workflow.md.
