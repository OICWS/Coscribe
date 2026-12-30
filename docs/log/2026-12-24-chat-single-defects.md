# Ten single defects in the chat (shipped)

Why: Ten reported defects of the chat had no cause in common, so they were fixed together, each
with its own test. Bugs 153, 167, 206, 263, 273, 283 and 321 of #1609, and 367, 369 and 382 of #1898.

## Shipped
- Amounts after an emoji keep every digit. "$125" read "\25".
- A file with a comma in its name comes back as one file card, not two. Messages sent before this
  keep their cards as they were: which comma was part of a name can't be known.
- A file whose own name has `%20` in it opens from its mention, not the file with a space there.
- A plan's title keeps the underscores and asterisks of file names.
- A question that runs over several lines shows its answer, not "Skipped".
- Searching conversations finds words anywhere in a name, not only in the part the list has room for.
- A reply that only filled, merged, converted or extracted something counts as one that changed files.
- A chat link to a slide goes there again when the deck is already open on another slide.
- A click on a file card before the app knows where the file is waits for the answer.
- The "/" menu explains the app's own commands in the interface language. A skill's description
  stays as its author wrote it.

## Not verified
- The Windows desktop app.
