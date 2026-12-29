# Keep a multi-line label in SVG when formatting it

## Shipped

A Q3 report used two SVG text lines for a single footnote. PowerPoint
displayed the label as two paragraphs in one frame. Changing the font size
or the colour of a few words used to convert the page to HTML (#2083).

Preserve the paragraph boundaries when matching the selected characters
and splitting the runs. A numeric prefix on the second line keeps that
paragraph's typeface and language. Keep the ratio between the font size and
the distance between baselines. A change in colour alone keeps the frame.

The save compares both paragraphs with the independent PowerPoint build.
Moving a word across the break fails that check even when joining the lines
would give the same text. Undo restores the previous presentation and page.

## Not verified

Office on Windows with the original fonts installed.
