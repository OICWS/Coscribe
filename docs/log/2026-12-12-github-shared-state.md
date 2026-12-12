# Sessions share work through GitHub's own fields, under one rule set (shipped)

Why: cloud Claude and Codex sessions cannot read each other's chats. Part of the rules lived in a
status comment per issue, in Codex task cards outside the repository, and in chats.

## Shipped
- `docs/workflow.md` rewritten around where each kind of information lives (issue body, sub-issues
  and their order, blocked-by, type and status, owner label, `Closes #N`, PR description, decision
  records), plus "Starting a task", re-checking before a PR, "Changing the plan" (any session, with
  evidence, at most five new issues a day across the repository, since every agent posts
  as one account), comment rules with author prefixes, and tool notes for
  Claude's REST access and Codex's connector.
- `AGENTS.md` points to those sections; its new-issue rule matches.
- Issue templates set the issue type; the task template is the body shape the workflow asks for.
  The PR template gains "Follow-ups", where a session that cannot edit GitHub asks the planner.
- Decision 0071 (proposed) changes 0070's rules: no status comments, no task-card difficulty,
  `astra` folds into `codex` (the six open `astra` issues were relabelled and the label deleted),
  no skill copy.

## Not verified
- Whether Codex's GitHub connector can set every relationship (it has created issues with a
  parent and a type, #1359 and #1360); the PR "Follow-ups" route covers what it cannot.

## Follow-ups
- `docs/plan.md` is about 600 lines against its own 150-line aim; prune it to direction and
  uncommitted ideas.
