# Sessions add no AI attribution to commits or pull requests (shipped)

Why: cloud sessions kept ending PR descriptions with a "Generated with Claude Code" line and
commits with `Co-Authored-By` / `Claude-Session` trailers, so the `signature-lines` check failed
and the maintainer removed them by hand. In cloud sessions those lines come from a session
reminder that yields to the user's own instructions, such as `CLAUDE.md`.

## Shipped
- `AGENTS.md` (which `CLAUDE.md` imports): a "No AI attribution in commits or pull requests"
  section, stated as the maintainer's instruction so it outranks the reminder. It keeps the
  project thread's `claude-projects-attribution` comment and `_Requested by_` line.
- `.claude/settings.json`: `includeGitInstructions: false` drops Claude Code's built-in commit
  and PR instructions (where its default attribution is asked for); the `attribution` keys stay
  empty with `sessionUrl: false`. The never-`--no-verify` rule those instructions carried is now
  in `AGENTS.md`.
- `.githooks/commit-msg` rejects a commit message with the same pattern `signature-lines` uses;
  `.claude/hooks/session-start.sh` installs it in every session, local ones included, and leaves
  a commit-msg hook that is not coscribe's in place.

## Not verified
- Whether the next cloud session's reminder still asks for the lines: only a new session shows it.
- The hook install on a real Windows machine (Git Bash runs it; `--path-format` needs git 2.31+).

## Follow-ups
- None.
