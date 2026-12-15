# Reject stale Word review edits inside the writer lock (#1381)

## Shipped

Word Read and the dedicated review pair now share each reader's observed revision. Check it under the same lock as EditDocumentReview, then compare the candidate's source bytes immediately before replacing the package. A peer save after the middleware check previously passed unnoticed.

## Checked

Both injected races failed on f2c5cfa9 and passed here. The peer saved after middleware or while preparing the review. Its bytes, text and single comment were preserved in both cases. 21 targeted Word, script attribution and guard tests passed, plus backend fast checks. Median one-paragraph review with thumbnails stubbed (five edits after warmup) was 12.46 ms on main and 12.80 ms here (+2.7%).

The review regression also reproduced a false conflict after a same-chat ReplaceDocumentText. All registered Word writers now advance the shared observation under lock. That sequence and the original peer conflicts passed in a 22-test selection.

## Not verified

Windows desktop Word and an independent writer acting between the last comparison and OS replacement. The in-process lock covers cooperating writers.

## Follow-ups

None.
