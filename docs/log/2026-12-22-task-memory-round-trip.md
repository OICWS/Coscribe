# Saving task memory unchanged keeps it as it was (Bug 75)

Why: the editor turned a remembered list into lines of text and back, so saving it unchanged made
numbers and true/false into text, split text with a line break, and deleted an empty list.

## Shipped
- Saving without a change sends nothing. After an edit, each line left alone keeps its item. The
  first-run values in the workflow editor follow the same rule.
- Text that a bare line can't carry (a line break, for example), or that looks like a number also in the
  list, is shown in quotes.
- A list emptied by hand is kept as an empty list. Clear still forgets the value.

## Not verified
- A browser session on Windows.
