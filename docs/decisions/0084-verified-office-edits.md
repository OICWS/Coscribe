# 0084. Verify an Office edit before publishing it

Status: proposed for #1549 stage 1. Builds on 0011, 0012, 0069 and 0076.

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

In the import-linter layer order the Excel comparison is internal to
`coscribe.tools.office.xlsx` in `coscribe.tools`, below the coordinator and web.
It takes workbook data and parsed operations without importing a host or eval.
A later shared engine extraction follows 0069. Adapters must reuse the comparison.

The XLSX adapter finishes the workbook in private, including recalculation,
and checks the staged fields. The existing `SingleFileCommit` reserves the path,
checks the original revision, publishes and confirms the verified bytes.
The feature-loss guard still protects the original by diverting to a copy.

## Consequences

An interactive receipt lasts for the call. It does not authorize a retry after a
restart. A host that supports recovery must persist operation evidence under 0076.
The first comparison covers the Excel tools' workbook model and caches. Other
formats, evaluation scoring and unsupported OOXML extensions remain separate.
