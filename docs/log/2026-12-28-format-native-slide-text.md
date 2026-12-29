# Format words on a PowerPoint slide without replacing the shape

## Shipped

The standalone PowerPoint editor offers `format` for unlocked text made of
ordinary runs. It accepts emphasis, font, point size, colour and paragraph
alignment. A range uses Unicode character offsets. Each paragraph boundary
counts as one newline, including an empty paragraph.

On the Q3 model deck, selecting words across two title lines used to fail.
The writer now splits just the affected runs, checks every paragraph's words
and carries each link and the surrounding run properties across the split.
The package check compares the exact planned output on publication. After a
split, the editor also reopens the file to check the words covered by each
run. It refuses to publish a late change to the words or selection.

Click and hover links on the same words must both cover every piece of a
split run. The format check compares the full actions, including tooltips,
and the ranges they cover in each paragraph. It rejects a missing link in
the middle of a word and preserves the actions on an empty run too.

Combining a partial format and a whole-title replacement on the same shape
could leave a suffix of the original text behind. Both orders are refused
before writing. Use separate inspected revisions.

## Follow-ups

#2083 tracks the controls and integration with files changed in PowerPoint.
Fields and explicit line breaks keep their existing restrictions.

## Not verified

Office: open the result in Windows PowerPoint and inspect the visible runs
and links in #2024.
