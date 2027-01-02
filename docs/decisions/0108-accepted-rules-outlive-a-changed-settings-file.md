# 0108: Accepted deny and ask rules hold until the person accepts new ones

Status: proposed (2026-12-30; Collins decided that accepted rules stay in force when the settings file
changes or is removed outside Coscribe, until the person confirms). Changes 0107. Extended by 0109.

## Context
0107 kept the `deny` and `ask` rules in force while something else in `.coscribe/` waits, as long as
`settings.json` was as the person accepted it. Rules are the person's until the person changes them,
so a change of the file made elsewhere is a proposal like any other.

## Decision
- **Accepting a folder keeps its `deny` and `ask` lists themselves** in `workspace-trust.json`, in the
  state folder, in place of 0107's record of the file.
- **They hold until the person accepts the folder again**, whatever `settings.json` says meanwhile,
  also when it can't be read as settings or is gone. Accepting replaces them with what the file holds
  then, or ends them when there is none. The card shows for that even when `.coscribe/` is empty.
- **The changed file waits whole**: its own rules, stricter ones too, `allow` and `env`.
- **The card in Task details says that the rules changed** and asks to confirm again, when the file's
  `deny` and `ask` lists differ from the accepted ones. It names the accepted rules that end on
  confirming. An `ask` rule the file now denies is not one of them, as the call is still held back.
- **A yes is for what the card showed.** The card has a revision of the folder's content and of the
  rules that hold meanwhile, and accepting sends it back. The server compares it with the content it is
  about to store. When they differ, nothing is accepted, the rules in force stay, and the card shows
  what is there now and asks again. The first **Use them** works the same way.
- A rule saved in Edit workspace › Rules is the person's own change and applies at once, as before.
  While accepted rules outlive their file, Rules is read-only until the person confirms.
- A record made under 0107 holds for the file it was made of, and is replaced by the rules themselves
  the next time the folder is read (0109).

## Consequences
- Someone who edits `settings.json` by hand confirms it before a rule they removed stops applying.
  So does someone who deletes it, or makes a new folder where an accepted one was.
- `WorkspaceFolders.accepted_settings` stays the one place to ask for the rules in force.
