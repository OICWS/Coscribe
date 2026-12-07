# Folder permission rules take Claude Code's form (shipped)

Why: #1207 step 3; decision 0063. A `.coscribe/settings.json` written for Claude Code's tools
should mean the same in coscribe now that the tools carry Claude Code's names.

## Shipped
- `Read(path)` also covers Grep and Glob, and `Edit(path)` also covers Write and MultiEdit
  (`conversation/workspace_permissions.py`). A path pattern may start with `./`, and `**/x`
  also covers `x` at the folder's root. Rules naming a tool by its old id still hold.
- The folder settings page (English and Chinese) shows rules with the current ids.

## Not verified
- On Windows (the path matching is the existing case-folded one, unchanged).
- Rules only decide calls that would wait for an approval, so a `Read` rule matters only where
  reading is gated; that is unchanged.

## Follow-ups
- Claude Code's `Bash(...)` rules and `:*` prefix syntax still mean nothing here; the command
  tool is `RunCommandInBackground`.
