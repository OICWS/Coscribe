# The closing check runs only where it is needed (shipped)

Why: after a request of many parts, every turn that wrote a file sent the request back to the model
beside the file. The writes now return what they changed, so most of those steps told it nothing
new. Row W4 of batch 48 in #1341.

## Shipped
- The step is left out when each file the turn wrote came with its whole list of changes, and the request can be
  held against them without a reader: what it says to replace (`Draft` to `Final`) was replaced and
  is left nowhere, and at most one more text, code or amount it names is there. It runs
  as before for a new file, a list that is cut or could not be made, and a request to take
  something private out.
- A code or amount of the request (`TRAIN-042`, `1,140`) that the files lack is named, as quoted
  words were already.
- A PDF that nobody asked for, beside an Office file, is no longer read for the check.
- A turn that ends without a word is asked twice instead of once. If the model still says nothing,
  the app says so in the user's language (Chinese or English) and names the files it saved.

## Not verified
- The effect on correctness and the number of model calls over the whole set: row W5 measures it.
