# Format words on a PowerPoint slide without replacing the shape

## Shipped

The standalone PowerPoint editor offers `format` for unlocked text made of
ordinary runs. It accepts emphasis, font, point size, colour and paragraph
alignment. A range uses Unicode character offsets. Each paragraph boundary
counts as one newline, including an empty paragraph.

On the Q3 model deck, selecting words across two title lines used to fail.
The writer now splits just the affected runs, checks every paragraph's words
and carries each link and the surrounding run properties across the split.
The package check still compares the exact planned output on publication.

Combining a partial format and a whole-title replacement on the same shape
could leave a suffix of the original text behind. Both orders are refused
before writing. Use separate inspected revisions.

## Follow-ups

#2083 tracks the controls and integration with files changed in PowerPoint.
Fields and explicit line breaks keep their existing restrictions.

## Not verified

Office: open the result in Windows PowerPoint and inspect the visible runs
and links in #2024.
