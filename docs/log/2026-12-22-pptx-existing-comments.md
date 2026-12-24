# Keep existing slide comments when the discussion cannot be read (shipped)

Why: adding a comment after a temporary read failure could replace an existing discussion
with the new comment alone. The same loss occurred when the comments file was damaged.

## Shipped
- Writes now stop before replacing a discussion that cannot be read without dropping entries.
  A missing file still starts a new discussion, and a damaged file does not prevent opening a deck.
- Regression tests use the comment API to create two comments and a reply, fail a new write,
  check that the stored bytes did not change, then retry with a readable file. Two simultaneous first comments must both survive.

## Not verified
- The permission error is simulated at the file read; native Windows file permissions were not tested.

## Follow-ups
- None.
