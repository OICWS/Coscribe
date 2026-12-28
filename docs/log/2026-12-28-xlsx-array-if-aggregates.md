# Refuse unverified array IF aggregates before saving wrong values

Bug 419 in #2065. On main `0b8953a2`, legacy single-result array formulas
that aggregate array-valued IF results could publish incorrect caches.
For amounts 1, 3, 4, 10 and criteria Skip, 7, Keep, 8:

| Array formula | Main | LibreOffice |
| --- | ---: | ---: |
| AVERAGE(IF(A2:A5<>"Skip",B2:B5)) | 4.25 | 17/3 |
| AVERAGE(IF(A2:A5="Keep",B2:B5)) | 1 | 4 |
| MEDIAN(IF(A2:A5="Keep",B2:B5)) | 0 | 4 |
| COUNT(IF(A2:A5<>"Skip",B2:B5)) | 0 | 3 |

COUNT also returns zero when a numeric zero or empty string is supplied
as IF's alternative. Explicit FALSE behaves differently from the omitted
alternative in the LibreOffice reference; the guard does not infer
Excel's logical-value conversion from that result.

The calculation pass recognises the actual array marker in the worksheet
XML, including a single-result array. In AVERAGE, MEDIAN and COUNT, an IF
that may produce an array is now unverified. The existing dependency
and cache-verification pass propagates that result, even through IFERROR.
The file's formula text is unchanged. A plain known-scalar IF, an IF
outside the aggregate and the other tested aggregates are unchanged.
This is a conservative refusal, not full support for every IF array
expression; it may refuse some arrays with explicit numeric alternatives.

Verification: registered ReadSpreadsheet followed by WriteCells, and
RecalculateSpreadsheet, name the affected formulas without altering source
bytes; independently seeded correct caches cannot be replaced by a wrong
new value. An already wrong cached result is not certified by explicit
recalculation. Candidate copies and LibreOffice checked seven original and
close variants against the unchanged engine. Controls include SUM, MIN,
MAX, SMALL, STDEV, direct aggregates, known scalar IF, named ranges,
array constants and nested expressions.

Not verified: Excel on Windows. In this cloud sandbox successful
publication is unavailable because the unchanged Linux document
reservation cannot create its abstract local socket. Positive controls
are therefore verified on calculation copies; the normal CI must verify
actual saves. Bug 420 (whole-column/table criteria) is separate.
