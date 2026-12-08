# ReviewWork reports in CheckDocument's shape (shipped)

Why: #1291 part 4. ReviewWork's reviewer answered in free prose, so the model had to read its
problems out of a paragraph, and the person could not open the place a problem was on.

## Shipped
- The reviewer answers as one JSON object (`REVIEW_ANSWER`, the last paragraph of its
  instructions): a summary and findings, each with a severity, a place (`page`, `slide`, `sheet`
  and `cell`, or `part`), the problem, and evidence and a fix. A claim about the source data that
  the evidence log does not back is an error finding.
- `runtime_lg/review_report.py` reads the answer into CheckDocument's result shape. Its `checked`
  field lists what the reviewer was given: the file, the previews, the evidence log. A finding with
  no usable place reads as `{"part": "the work"}`. A reply that holds no such object comes back as
  its text, as does one with prose beside the object or a finding in another shape, so no part of a review is dropped.
- In the chat, an opened ReviewWork call lists its summary and findings the way CheckDocument's
  do, and a place opens the file there. A review that named no file opens nothing.

Checked live with DeepSeek in the app: a review of a 4-slide deck with text off slide 3 returned
three error findings (the reviewer ran CheckDocument itself), and `Slide 3` opened the deck at
slide 3 (`screenshots/2026-12-08-review-work-findings.png`).

## Not verified
- On Windows; with models other than DeepSeek, which may answer in prose more often (that reply is
  passed on as text).

## Follow-ups
- The page check's false "empty page" (see `2026-12-08-check-document-jump.md`).
