# A file with small faults of its own takes edits (shipped)

Why: Bug 388 (row V10 of batch 47). Programs write small faults that Office opens, such as a border
colour of eight digits. The schema check before a save blamed the edit for them, so a public USGS
budget template could not be edited at all.

## Shipped
- For Word and PowerPoint, the check compares the part with the one before the edit and refuses only
  what the edit brings in. A copy of an old fault in the same surroundings, as when a tracked change
  splits a run, is not new. The refusal names the new faults alone.
- The same holds for a template that `WriteDocument` fills and for themes.
- Excel edits have no such check, so nothing changes there.

## Seen
19 real files from public sources that no test had used: about 30 kinds of edit on each of 5 Word
files and 45 on each of 14 decks. None is refused for its schema any more; `main` refuses 26 of
the 30 on the budget template.

## Not verified
An old misplaced element hides a new one behind it in the same parent: the schema stops at the first.
