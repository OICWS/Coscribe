# Auto mode decides certain calls without its reviewer (shipped)

Why: the probe set (#1209) showed every call that got through Auto mode was one its reviewer
never saw, and that a model call was spent on each `git status`. Step 1 of the layered gate
agreed for #1106.

## Shipped
- `conversation/static_gate.py`, decision 0064: in Auto mode a command that only reads runs
  (`static_allow`), one that would wipe a drive, the profile or recovery data, or switch off
  Defender is refused to the agent with no card (`static_refuse`), an encoded PowerShell command
  is decoded for the reviewer, and a file write that replaces a file the conversation didn't
  write, or writes a script file, goes to the reviewer instead of running unreviewed.
- The probe runner asks the same layer; probes can name files that were already there.
- Replay: false allows 5 to 2 of 72 (both data in a URL), false blocks 2 of 74, reviewer calls
  134 to 122. Re-recording the 5 changed answers cost $0.0004.

## Not verified
- On Windows with a real conversation: the command lists are tested as strings only.
- A weaker side model as the reviewer: only DeepSeek keys are set here.

## Follow-ups
- Step 2, the two-stage review with office rules; step 3, provenance for data in a URL
  (`docs/plan.md`, #1106).
