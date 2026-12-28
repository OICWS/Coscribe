# Recognise a change inside a slide's chart or picture

## Shipped

A number can change in the embedded worksheet while the slide and chart
XML and the previous slide hash all stay the same. The build record now
covers the bytes of embedded images, native charts and their related
parts. A worksheet check uses the same comparison as the panel, so a
repacked workbook with unchanged contents still matches.

Missing evidence for a slide with dependencies, an unreadable workbook or
an external chart source rules out a match. The existing file revision,
package comparisons, local edit proof and output checks still apply.

Across two model-generated quarterly reviews, the check recognised all
21 chart, workbook and paired changes. It accepted the seven repackings
with no data changes. The original slide hash missed worksheet-only edits.

## Follow-ups

#2083 uses this record alongside drawing identity to choose a slide's
editor. Slides saved in earlier versions need a separate comparison
against a fresh build from their recorded inputs.

## Not verified

Office: repeat with the complete chart and workbook parts from a
PowerPoint save in #2024.
