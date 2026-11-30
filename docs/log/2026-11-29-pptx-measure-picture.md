# Redrawing a picture as a slide: measured numbers and one text box per label (shipped)

Why: OfficeVal's nine picture-to-slide dev tasks averaged 0.38. The pages looked right, but the
checks on position, size, colour and font size failed, because the model judged those numbers by
eye. A two-line label written as two `<text>` elements also became two text boxes, so a check
looking for "是否重大问题？" found two halves. In 056 that single split cost the decision node,
the row order, the arrows and the branches.

## Shipped
- **`measure_picture`** (`tools/office/pptx/picture_measure.py`), a read-only deck tool. It uses
  Pillow only and lists a picture's boxes (fill, border colour and width, corner radius),
  diamonds, ellipses, lines, arrows, connectors and outline frames, and its text lines with a
  font size, all in page coordinates with the picture fitted in proportion and centred. It cuts
  the picture into measured regions first, as SlideCoder (EMNLP 2025) and DCGen (FSE 2025) do.
  The pptx-pages skill's redraw steps now send the model to it.
- **One text box per label.** The compiler joins `<text>` elements that follow each other, share
  every attribute but `y`, and sit one line apart. They become one text box with a paragraph per
  line.
- **Elbow arrows are elbow connectors.** A `<path>` or `<polyline>` of two or three straight
  legs (one or two bends) becomes PowerPoint's `bentConnector2`/`bentConnector3`, with flips
  (and a turn for an elbow that starts and ends upright) placing it, so it reads and drags as one
  connector. The skill used to tell the model to put an arrowhead on a `<polyline>`, which the
  page check refuses; it now says one `<path>`.
- **No stray whitespace in runs.** The compiler drops the whitespace between the emitter's XML
  elements, which readers that join a run's text nodes took as line breaks.

## Checked
I rebuilt the deck pages saved from earlier OfficeVal dev runs with this engine and graded them
again; no model calls were needed.
- No deck scored lower.
- 056 rose in all five runs, by 22 to 31 points out of 92.
- 051 rose by 4 points in both runs.
- 055 rose by 3 points.
- Elbow connectors, on the same decks: 051 +1 and +4, one 056 deck -3 (that check takes an L's
  whole frame as the line, so the connector's frame now meets a label it did not touch before).

A live run of eight redraw tasks with the tool and the skill's font-size wording (one run each,
before the elbow change): 055 0.35 to 0.57, 056 0.25 to 0.47, 052 0.66 to 0.72, 053 0.33 to
0.32, 051 0.17 to 0.08; two tasks lost to proxy errors.

Separately, two full runs with the tool showed the agent calls it on its own.

## Not verified
- Whether full runs score higher: the measured numbers still have to be used by the model, and in
  the two runs it used them for layout (rows aligned exactly) but not for font sizes.
- Elbow connectors in PowerPoint itself: LibreOffice draws all nine directions right after a
  `bentConnector2` flipped across was swapped for `bentConnector3` (LibreOffice mirrors that
  one wrongly); the turned ones follow the file format but were not opened in PowerPoint.
- Dashed frames are not found as boxes, and some letters' strokes come out as short lines.

## Follow-ups
- Find dashed frames by joining collinear dashes.
- A label centred in a shape could become that shape's own text.
