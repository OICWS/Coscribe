# Word paragraph edits through local MCP (shipped)

An agent needs to distinguish the same phrase in a heading and a table
cell before changing a Word file. The new DOCX Editing guide walks a host
through finding the right paragraph and checking the saved copy.

## Shipped

The [Claude Code and Codex plugin](../../plugins/docx-editing/skills/docx-editing/SKILL.md)
uses the two local Word tools in the [MCP adapter](../../office-agent/packages/coscribe-mcp/src/coscribe_mcp/word.py).
The adapter passes the file revision, paragraph number and complete text to
the [shared engine](../../office-agent/packages/coscribe-docx/README.md).
It keeps file access within the configured folder. The HTTP tools and the
registered app tools are unchanged.

The stand-alone wheel test edits a repeated phrase in one table cell.
The app and a local stdio client also make byte-identical copies of a
document with headers, a picture, a list and tables. The Microsoft
Open XML SDK checks the source and both copies.

## Not verified

Opening or saving the files in desktop Microsoft Word on Windows.
An agent selecting tools during a real model session. The tools need a
checkout build and no release was made.

## Follow-ups

Word form filling and Excel input edits are separate steps of Batch 48 P.
