# Hooks, the script policy and workspace rules hold in workflows (shipped)

Why: a person's own blocking rules are meant to hold everywhere. A workflow's steps now follow them as
a conversation does (decision 0103).

## Shipped
- Every step of a workflow, and every step TestWorkflow runs, is checked against PreToolUse hooks, the
  script policy's `forbidden` rules and the workspace's `deny` and `ask` rules. A rule that denies stops
  the step with the rule in its error. One that asks puts the run on "needs approval".
- The run page says which call a rule asks about, for a tool or script step too, in the interface's
  language. The rule itself is shown as written.
- An agent step limited to a list asks before a call to a site or a folder it doesn't declare, for every
  tool that takes one.
- A workspace rule with a path covers both ends of MoveFile and CopyFile, a moved folder's files, and
  the file EditPdf, ConvertFile and EditDocumentStructure save to. It follows links, Windows junctions
  and short names for every tool.
- The script policy's `forbidden` rules cover background scripts.
- The Rules panel, the website and the README say that rules apply to workflow steps.

## Not verified
- Windows: the packaged app. The tests for a junction and a short name run in the Windows job.

## Follow-ups
- none
