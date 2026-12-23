# Calls that are nearly right run the first time

Why: a refused call costs the model a whole step. In recorded small edits the model wrote `code` for
`script`, left out a script's `description`, or put `overwrite` inside a `WriteCells` block, and it
checked an edit again by script after a clean receipt (Batch 46 T12 in #1341).

## Shipped
- `runtime_lg/certain_arguments.py` puts those arguments where the tool expects them, before the
  approval, so the card and the audit log show what runs. A script without a description has an
  empty one.
- A call that could mean two things is unchanged: both `code` and `script`, blocks that disagree on
  `overwrite`, or a block's value next to one for the whole call.
- The line the model reads with a clean receipt says not to check that edit again with a script.

## Measured, not changed
- The folder brief does not delay the answer: it is written in the background and goes with a later
  message, so a one-file edit keeps it.
