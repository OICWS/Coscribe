# 0084. Verify an Office edit before publishing it

Status: accepted (2026-12-20, maintainer; #1549 closed 2026-12-18 with Excel, Word, PowerPoint, PDF and scoped script edits verified). Builds on 0011, 0012, 0069 and 0076.

## Context

A workbook can keep every ZIP part and still lose a chart cache or change a
column width outside the edit. A successful write alone does not prove scope.

## Decision

The format engine compares the original and the finished candidate by object and
field. The tool supplies targets from its parsed arguments. The receipt groups
the actual differences into three classes.

- Requested changes identify objects selected by the edit, such as a cell,
  conditional rule or chart series. An unchanged input has no entry.
- Allowed consequences identify derived changes separately. Examples include
  a recalculated result, a refreshed chart cache and fitting a written column.
- Collateral changes name everything else in the comparison and stop the save.
  An unverified formula result also stops replacement. Never invent a zero.

The Excel field model and difference classification live in `coscribe-xlsx`
under decision 0069. The app binds parsed operations to fields before writing.
The scorer uses the same engine, keeping benchmark-only probes in evals.
The engine imports no host or eval code. Adapters must reuse the comparison.

The Word writer and preservation scorer share the DOCX field comparison in
`coscribe-docx` under the same boundary. The app binds paragraph edits and
checks the intended paragraph and generated ID values against the staged bytes
before publication. The read-only comparison can only report observed changes.

The XLSX adapter finishes the workbook in private, including recalculation,
and checks the staged fields. The existing `SingleFileCommit` reserves the path,
checks the original revision, publishes and confirms the verified bytes.
The feature-loss guard still protects the original by diverting to a copy.

## Consequences

An interactive receipt lasts for the call. It does not authorize a retry after a
restart. A host that supports recovery must persist operation evidence under 0076.
The comparisons cover Excel (`coscribe-xlsx`), Word (`coscribe-docx`), PowerPoint
(`coscribe_pptx.verification`) and PDF (`coscribe_pdf.differences`). Each format
owns its field model. Benchmark-specific probes remain in the scorer.
