# 0071: GitHub is the shared memory between sessions

Status: proposed (2026-12-12, at the maintainer's request). Changes 0070:
`docs/workflow.md` rules on status comments and task-card difficulty. Claiming a task: changed by 0101. Identity labels: changed by 0092.

## Context
Work is done by cloud Claude and Codex sessions that cannot read each other's chats and end after
a task. Rules and state lived partly in chats, in a status comment per issue on the Plan issue and
in Codex task cards kept outside the repository, so a new session could not rebuild the picture,
and comments reached nobody unless someone happened to look.

## Decision
- State lives in GitHub's own fields: the issue body (edited in place) for what a task is now;
  sub-issues and their order for structure and priority; blocked-by for real dependencies; the
  issue type and status field for where it stands; `Closes #N` for the
  Development link. The PR description says how it was done and what is left.
- Comments are events (findings, acceptance, a question, a handover), prefixed with the author.
- Any session may change the plan with evidence; the planner triages and orders.
- One rule set for every agent, in `docs/workflow.md`, reached from `AGENTS.md` (which `CLAUDE.md`
  imports). No agent-specific skill copy, no GitHub Projects, no external scheduler or store.
- Task cards carry no difficulty. The Plan or PR description records the owner (0092).

## Consequences
- A Codex task is handed over as the issue link; its rules come from the repository.
- Every session posts as the same account, so the Plan task or PR description, not the assignee
  or the author login, says who holds a task.
- A skill would need two copies (`.claude/skills/`, `.agents/skills/`) or a symlink Windows checkouts
  break, for text both agents already read; revisit only if the rules outgrow one document.

Retired wording: "keeps one status comment per issue on the Plan issue, edited in place", "A Codex task card states its difficulty (small / demanding)"
