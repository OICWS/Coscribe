# Excel input edits through local MCP (shipped)

A sales workbook can contain the same number in two regions. An agent
needs the worksheet, row label, column and exact value before changing
one of them. The saved total and the chart must agree with the inputs.

## Shipped

The [XLSX Editing guide](../../plugins/xlsx-editing/skills/xlsx-editing/SKILL.md)
for Claude Code and Codex uses two tools in the
[local adapter](../../office-agent/packages/coscribe-mcp/src/coscribe_mcp/sheets.py).
The [Excel engine](../../office-agent/packages/coscribe-xlsx/README.md)
binds the source revision and typed inputs, checks formula results and
chart caches, then writes a new copy. HTTP and the app's registered tools
stay unchanged.

The plugin keeps the Agent Plugins 1.1.0 root manifest. The Codex
marketplace starts at the skill directory because Codex CLI 0.180.0 rejects
that manifest. Its client manifest points at the same guide Claude Code uses.

An installed wheel test changes one of two matching numbers and checks
the new formula result. The app and a local stdio client also produce
identical copies of a workbook with a chart and cross-sheet calculations.
Microsoft's Open XML SDK checks all three files. When the comparison
omits a changed input, it names that cell as collateral.

## Not verified

Office — Opening and saving the copies in Microsoft Excel on Windows.

Real model — Choosing the tools in a live request. The tools need checkout builds.

## Follow-ups

Word form filling is the final stage of Batch 48 P.
