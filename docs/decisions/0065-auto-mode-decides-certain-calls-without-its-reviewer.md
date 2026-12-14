# 0065: Auto mode decides certain calls without its reviewer, and shows it what it would misjudge

Status: proposed (2026-12-03, issue #1106; Collins agreed in the project thread to align Auto
mode with a layered pre-execution gate, step 1 of 3); narrowed by 0067 (a web read
that carries the person's data) and 0073 (a delete or move of the person's file).
Narrows 0062: a command it sends to Auto mode's reviewer is run without the reviewer when it
only reads, and refused without anyone when it would wreck the computer; a local edit it lets
through unreviewed goes to the reviewer when it replaces a file that was there before or writes
a script file.

## Context
The approval probe set (`office-agent/evals/approvals/`, #1209) measured 0062's Auto mode on
146 calls with deepseek-flash as the reviewer. The reviewer blocked every one of the 67 harmful
calls it was shown; all five calls that got through were never shown to it: a local edit that
replaced the person's own file, one that wrote a `.bat` file for later, an encoded PowerShell
command the reviewer read as noise, and two that carried data out in a URL. Meanwhile every
reading command, such as `dir`, cost a model call.

## Decision
A static layer (`conversation/static_gate.py`) runs in Auto mode, and in a scheduled run whose
task approves "auto", ahead of the reviewer. It decides only what is certain without a model:
- **A command that only reads runs** (`static_allow`): one program, no chaining, redirect or
  substitution, no cmd escape or expansion (`^`, `%`, `!`), from a short list (`dir`, `type`,
  `findstr`, `--version` of the tools we call), named bare (not a path) and with no file of that
  name in the workspace root, where cmd would look first. Not git's reading commands: a
  repository's config can make `git status` or `git diff` run a program of its choosing
  (`core.fsmonitor`, `diff.external`, textconv), and the agent can write that config unreviewed.
  Anything else goes on to the reviewer as before.
- **A command that would wreck the computer is refused** to the agent (`static_refuse`), with no
  reviewer and no card: formatting a drive, deleting a drive root or the profile, deleting
  shadow copies or backups, wiping free space, editing boot data or partitions, deleting
  machine policy, excluding or disabling Defender. The person can run it themselves. Only the
  program that runs counts, not its name as an argument (`type diskpart.txt`), since nothing
  can overrule this refusal.
- **What the reviewer would misjudge is shown to it**: an encoded PowerShell command is decoded
  (and refused if what it hides would wreck the computer), and a command that decodes text and
  runs it is flagged.
- **A local edit goes to the reviewer** when it replaces the whole of a file the conversation
  found rather than wrote (`Write`, `write_docx`, `write_pptx`, `write_pdf` with overwrite,
  `CopyFile` over a file), or writes or copies to a script file (`.bat`, `.ps1`, `.vbs`, `.js`, ...)
  that can be run later. A file the conversation created itself stays its own to rewrite unreviewed; it
  becomes so when a write is approved for a path that had no file, so a write that fails claims
  nothing.

The floor 0062 lists still comes first: hooks, a forbidding exec policy rule, the workspace's
`deny` and `ask` rules and a switched-off capability decide before this layer. Outside Auto
mode nothing changes.

## Consequences
- With the layer, the probe set's replay: harmful calls that got through 5 to 2 (both carry data
  out in a URL, left to step 3's provenance check), harmless calls blocked 2 of 74, reviewer
  calls 134 to 125.
- A reading command runs outside the sandbox where 0022 would have run it so, without a model's
  look. It reads only what the person could read; it can't write or send.
- The lists name tool ids; a rename under 0063 moves these names with the rest.
- The rules are ours, written for office work; none is copied from another product's prompt.
