# Filling Word form fields in a new copy (shipped)

A checked box may store its state separately from the mark shown on
the page. A list can show a name and store a code. Both have to agree
after an edit, even when several answers share a paragraph.

## Shipped

The [Word engine](../../office-agent/packages/coscribe-docx/README.md)
locates body controls and legacy fields by place and name. It binds the
file revision and each exact answer before changing any of them. A locked
field stops the batch and the refusal names it. The writer checks each
saved value, its display and formatting, and the rest of the package.
Legacy number fields keep only the displayed amount. The writer checks
its value and unit and refuses a change that needs rounding.
It also reads a legacy date back from its display and refuses a format
that loses the month, day or century. Two check states must have distinct
marks even when a symbol font's name uses different capitalization.

The app and [local MCP tools](../../office-agent/packages/coscribe-mcp/src/coscribe_mcp/word.py)
use the same copy path. Both paragraph and form copies require a fresh
name in an existing directory. The [Claude Code and Codex guide](../../plugins/docx-editing/skills/docx-editing/SKILL.md)
shows how to inspect the result.

The Codex catalog now starts at the skill directory. Like XLSX Editing,
this keeps a single guide for both clients and lets Codex CLI 0.180.0
install it alongside the Agent Plugins 1.1.0 root manifest.

A synthetic form has check boxes, text, a list in a table and a locked
answer. The app and a local stdio client produce identical copies.
Microsoft's Open XML SDK checks the original and both copies. Tests
also inject changes to a nearby label, the lock and a stored value.

## Not verified

Office — Opening and saving the forms in Microsoft Word on Windows.

Real model — Choosing the tools in a live session. The tools need checkout builds.

## Follow-ups

The copy path leaves out complex controls, unmarked blank lines and
answers in headers. Existing app tools keep their behavior.
