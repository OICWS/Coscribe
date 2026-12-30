# A request of many parts is held against the saved files before the turn ends (shipped)

Why: in the 2026-12-20 benchmark analysis (#1341) the most common failure was one small item of a
long request left undone or worded differently, with a reply that said it was done.

## Shipped
- `runtime_lg/request_check.py`: when a turn that wrote a Word, Excel, PowerPoint or PDF file stops
  and the request has five or more parts, the turn-end check sends the request back once with what
  the saved files hold: their text when short, otherwise their headings, tables, sheets, slide
  titles, bookmarks, headers and footers in order. It names the quoted words of the request that
  are in none of them. The model compares and fixes, or ends with one sentence.
- It is not sent for a short request, after a question to the user, or twice in a turn. Stored
  secrets in the files are blanked in it, and neither Auto mode's reviewer nor another
  conversation reads it as the user's words.
- Where the request and a source file disagree, the note says the request wins and the user is
  told what the source has.

## Measured (`opencode:deepseek-v4.1-flash`, the 12 tasks the analysis names)

| Round | Passed | Sum of the share of checks passed | Model calls | Cost | Time |
|---|---|---|---|---|---|
| Before, 1 | 1 | 4.10 | 386 | $0.34 | 2,356 s |
| Before, 2 | 4 | 6.96 | 473 | $0.38 | 2,899 s |
| After, first wording | 1 | 3.70 | 467 | $0.44 | 3,136 s |
| After, 1 | 2 | 4.88 | 453 | $0.36 | 2,730 s |
| After, 2 | 4 | 6.96 | 518 | $0.38 | 2,841 s |

- No gain in tasks passed, and no drop beyond the spread between two rounds of the same code. The
  three after rounds average 9% more cost and 12% more calls than the two before.
- In the last two rounds the note was sent 24 times and the model changed a file after 3 of them.
  Two were wordxr_001: the request says to set the status to Final, a source file says Published.
  The status was wrong in both before rounds and in the first after round, which lacked the
  sentence on conflicts, and right in both rounds with it.
- Several of these tasks check things their request does not state or contradicts (a sheet or page
  order, a heading), so they can fail with every stated item done.

## Not verified
- Only this model was measured. A stronger model may need the note less often.
