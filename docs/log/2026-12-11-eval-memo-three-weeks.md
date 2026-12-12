# Dev task docx/02 accepts "three weeks" as well as "3 weeks" (shipped)

Why: in 3 runs of `docx/02-memo-from-pdf` on the OpenCode Go route the memo was one page and kept
the notice period every time, but 2 of 3 wrote "three weeks'", which the fact `["3 weeks"]` did
not accept, so they scored 9/10 on a wording miss.

## Shipped
- `evals/docx/tasks/02-memo-from-pdf/expect.json`: the fact is `["3 weeks", "three weeks", "21 days"]`
  (a list inside a fact is read as alternative spellings).

## Not verified
- No new model run: only the expected spellings changed. `tests/test_evals_docx.py` and the
  re-check of a saved run (`--check-only`) read the file.

## Follow-ups
- None.
