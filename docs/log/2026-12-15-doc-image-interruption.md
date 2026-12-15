# Verify Doc text and image consistency after process exit (#1381)

## Shipped

A same-name upload takes a free asset name. The block commit switches the paragraph and the reference in one Markdown replacement. Exercise both sides of this existing publication point in a separate process without running cleanup.

## Checked

All seven Doc commit tests and Ruff passed. Forced process exit immediately before and immediately after replacing the body. A new app reopened the Doc through its panel API and fetched the referenced image. Before publication it returned First with the original PNG, after publication Second with the replacement. Both images matched byte-for-byte and decoded.

## Not verified

Power loss, storage failure, orphan cleanup and changes made outside the Doc panel.

## Follow-ups

None.
