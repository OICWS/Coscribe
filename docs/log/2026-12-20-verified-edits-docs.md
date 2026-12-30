# Describe the verified Office edits in the architecture and document docs (shipped)

Why: a doc audit of `main` at 67995a17 (2026-12-20) found ARCHITECTURE.md, the document entry
points, the document lifecycle and both Office runtime documents still describing the state
before decision 0084: direct saves, an empty migration target and a read-only MCP adapter.

## Shipped
- `ARCHITECTURE.md`: the shared `SingleFileCommit` and the 0084 verified edits with their
  receipts, target-scoped script edits, the full layer contract, `docs/log/` as the record of
  what shipped, and the Windows limit as it stands.
- `docs/document-entry-points.md`: the Word, PowerPoint, PDF, script, generated and imported
  slide rows and the MCP row; the coverage counts are marked as the df52a6d5 baseline.
- `docs/document-lifecycle.md`: a 0084 row, the imported-PPTX row, the 0.2.0 MCP writes and
  their limits, the release issue and the roles sentence.
- `docs/office-runtime.md` and `docs/office-runtime-validation.md`: the durable answer and
  the single-file receipt are separate claims; the shipped first slice and the old
  observations are dated.

- Decision 0084 is accepted (Collins, 2026-12-20) and names the four formats it covers.
- `docs/doc-map.toml` maps these four documents to `tools/office/`, `tools/_document_commit.py`
  and `office-agent/packages/` (Collins, 2026-12-20), so a PR there checks them.

## Not verified
- No local pytest run (no project environment in this session); CI runs the doc tests.

## Follow-ups
- ARCHITECTURE.md's engine paragraph (five engines, the MCP tools, the PPTX Editing plugin and
  both marketplace files) waits for #1767, which edits the same lines.
- `office-agent/pyproject.toml` cites "ARCHITECTURE.md's 范围边界 section"; the section is "Scope".
