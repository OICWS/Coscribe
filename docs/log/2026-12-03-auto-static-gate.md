# Auto mode decides certain calls without its reviewer (shipped)

Why: the probe set (#1209) showed every call that got through Auto mode was one its reviewer
never saw, and that a model call was spent on each `dir`. Step 1 of the layered gate
agreed for #1106.

## Shipped
- `conversation/static_gate.py`, decision 0064: in Auto mode a command that only reads runs
  (`static_allow`), one that would wipe a drive, the profile or recovery data, or switch off
  Defender is refused to the agent with no card (`static_refuse`), an encoded PowerShell command
  is decoded for the reviewer, and a file write that replaces a file the conversation didn't
  write, or writes a script file, goes to the reviewer instead of running unreviewed.
- Codex's review: git's reading commands are left to the reviewer (a repository's config can make
  them run a program), a program counts only by its bare name and only when no file of that
  name sits in the workspace root, quoted or escaped wrecking commands are refused too, and a
  file becomes the conversation's own only when it had no file before.
- The probe runner asks the same layer; probes can name files that were already there.
- Replay: false allows 5 to 2 of 72 (both data in a URL), false blocks 2 of 74, reviewer calls
  134 to 125. Re-recording the 5 changed answers cost $0.0004.

## Not verified
- On Windows with a real conversation: the command lists are tested as strings only.
- A weaker side model as the reviewer: only DeepSeek keys are set here.

## Follow-ups
- Step 2, the two-stage review with office rules; step 3, provenance for data in a URL
  (`docs/plan.md`, #1106).
