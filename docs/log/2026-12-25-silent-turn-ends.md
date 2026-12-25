# A silent turn says how far it got (shipped)

Why: a model that stops without a word was asked once, and then the user could still see no reply.
The closing check after a request of many parts named only the quoted words that were missing.
Row W4 of batch 48 in #1341.

## Shipped
- A turn that ends without a word is asked twice instead of once. If the model still says nothing,
  the app says so in the user's language (Chinese or English) and names the files it saved.
- A code or amount of the request (`TRAIN-042`, `1,140`) that the files lack is named in the
  closing check, as quoted words were already.
- A PDF that nobody asked for, beside an Office file, is no longer read for the check: it is a
  rendering of the work.

## Not done
- The closing check still runs after every request of many parts. Leaving it out where the lists of
  changes seemed to settle the request was tried and dropped: a list says what changed, not that
  every part of a request in plain words was done, or that a condition in it was met.

## Not verified
- The effect on a whole set of requests: row W5 measures it.
