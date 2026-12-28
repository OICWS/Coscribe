# Refuse unverified Excel exclusions instead of publishing wrong totals

Bugs 422 and 423 in #2065 share one classifier. An operand that resembled a
number, clock or date could fall through to IronCalc's native criteria
predicate. In mixed data it could omit numeric rows even when the excluded
identifier was absent. For a localized date it could omit every date.

The calculation copy now delegates only recognized calendar spellings within
that ambiguous class; unsupported spellings are marked unverified before
publishing affected caches. The original formula and file are not rewritten.
The calculator also confuses percentages and timestamps: the native predicate
omits numeric rows, and a literal text rewrite would include the matching
fraction (for example 0.5 for 50%). The independent review found a mixed
column regression in the first candidate. Until these interpretations can
be verified, the edit names the affected formula and leaves the file alone.
This deliberately refuses some previously successful edits, not just wrong
totals. The existing bounded rewrite for clear codes such as `2026-001`, normal
numeric comparisons, and the separate wildcard predicate are unchanged.

On main `2c7cd99c`, the saved calculation copies held 4 rather than 17 for
a phone-style label, 5 rather than 18 for an absent code, and 0 for each
day-first date spelling. LibreOffice on the Linux test host returned 17, 18
and 18 respectively; a locale treating the operand as the date could return
17 for the dates, but not 0. Independent LibreOffice checks for the codes
50%, 2026-12-27T09:00 and 2026-12-27T99:99 confirmed the excluded-label
sum of 17 and average of 17/3, rather than 4 in the first candidate. Tests call both WriteCells and
RecalculateSpreadsheet, assert a named refusal leaves every byte untouched,
and follow a dependent arithmetic formula. Calendar, decimal and unambiguous
code controls still produce verified numbers.

Not verified: Windows, desktop Excel or other Excel locales. The local Linux
sandbox blocks the abstract socket used for final publication, so positive
controls were checked on real calculation copies; CI must cover successful
publication as usual. No file-lock setting or check was changed.

## Codex review: numbers with surrounding whitespace

The initial PR candidate misclassified a padded decimal criterion such as
`<> 2.5` as literal text. An ordinary 2.5 row was therefore included: sum
18, count 4, rather than 17 and 3. Delegating the original padded comparison
to the calculator instead gave sum 0 and count 0. LibreOffice confirmed 17
for leading, trailing and surrounding whitespace, signed and scientific
forms; on mixed numeric and padded-text values it excluded both (sum 14).
Until the numeric interpretation is verified, a padded numeric exclusion
is named as unverified and publication is refused. Plain numeric and
ordinary padded-text comparisons remain unchanged. Ten new candidate
regressions fail on the exact review head and pass after the fix; registered
write and recalculation refusals preserve the original bytes.
