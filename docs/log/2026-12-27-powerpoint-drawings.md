# Recognise an unchanged slide drawing after PowerPoint saves (shipped)

## Windows measurement

Before choosing a comparison for #2083, we measured three desktop saves of
an eight-slide Chinese quarterly review from the model recording. PowerPoint
16.0 build 20326 reopened all eight slides of each copy on Windows. The
copies were an unchanged forced save, a new title on slide 2 and a glow on
that title. The report included before and after hashes and slide XML with
its relationship files. It did not include the entire saved presentations.

Even the unchanged save rewrote all eight slide parts and all eight
relationship files. Across that package, 76 parts changed, five disappeared,
four were added and two matched. All shape names and IDs survived. On the
drawings, the observed differences were a zero transform on the root group,
the chart and notes relationship numbers, table row and column IDs, and
omitted empty paragraph properties in table cells.

## Shipped

The build manifest records a drawing digest alongside the existing slide,
source, archive and package hashes. The panel read reports whether the
drawing and its source still match their record. The digest includes the
canvas dimensions, native slide ID, part name, drawing XML, link types and
destinations. It allows only the measured rewrites on a copy. The bytes
behind links to workbooks, notes or pictures need a separate check.

Replaying the 24 captured slide and relationship pairs against the original
package found no changed drawings on the forced save and only slide 2 on
each intentional edit. The original hashes still detect all three saves.
Regression tests also change a chart reference, cell, group, transform,
extension and either canvas dimension by one EMU. A full rebuild still refuses
to overwrite the changed file.

## Follow-ups

#2083 covers the separate steps of editing one verified page in the current
file, editing a changed drawing natively, undo and reading expressible
changes back into SVG. This comparison alone cannot authorise a save.

## Not verified

Windows and Office: play and edit the final round-trip decks in #2024.
No full file saved by PowerPoint was supplied for local replay.
