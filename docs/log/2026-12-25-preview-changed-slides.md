# The preview after an edit shows the changed slides (shipped)

Why: after an edit the model called PreviewSlides, then opened one picture per changed slide with
ViewImage. Each look sends the whole conversation again. Row W3 of batch 48 in #1341.

## Shipped
- PreviewSlides returns the slides that this request changed and that were not shown since, in one
  picture with the result: one slide at 1100 pixels, up to four at 760 each, up to nine at 500.
  More are named, and the next call shows them. Slides past `max_slides` are drawn too.
- A slide counts as changed when what it is drawn from differs (its own part, layout, master,
  charts, pictures), whichever tool or script wrote it. A moved slide or new notes do not count.
- `PreviewSlides` is among the tools shown with the first read of a PowerPoint file, so it is found without a search.
- Only a model known to read pictures gets one it did not ask for; any other gets a line of text.
