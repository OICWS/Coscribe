# Long browser text says what is missing

Why: A long page or label could silently lose the last part of its text; a
clipped page script result did not explain how to read the omitted part safely.

## Shipped
- ReadPageText reports the normalized text range returned and offers the next
  offset on the same live tab and label. Each read retains the 20,000 or 2,000
  UTF-16-unit limit. A changed page needs a fresh read; no snapshot is saved.
- RunPageScript keeps its 5,000-character result limit and explains how to read
  smaller portions of an unchanged read-only value, not rerun a mutating script.
- Tool permissions, site checks and saved-login restrictions are unchanged.

## Not verified
- A native Windows session; the desktop regression uses its command queue and
  a synthetic page, not a live site.
