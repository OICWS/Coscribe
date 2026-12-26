# The preview after an edit shows the changed slides (shipped)

Why: after an edit the model called PreviewSlides, then opened one picture per changed slide with
ViewImage. Each look sends the whole conversation again. Row W3 of batch 48 in #1341.

## Shipped
- PreviewSlides returns the slides that this request changed and that were not shown since, in one
  picture with the result: one slide at 1100 pixels, up to four at 760 each, up to nine at 500.
  More are named, and the next call shows them when the picture is supported and verified. Slides
  past `max_slides` are drawn too.
- A slide counts as changed when what it is drawn from differs (its own part, layout, master,
  charts and pictures), whichever tool or script wrote it. A change to shared drawing inputs
  (canvas, theme, table styles, embedded fonts, text defaults, line breaking, slide numbering
  or title placeholders) puts every slide back in the preview. Moving a slide or editing notes
  does not count.
- `PreviewSlides` is among the tools shown with the first read of a PowerPoint file, so it is found without a search.
- Only a model known to read pictures at its actual endpoint gets one it did not ask for. A
  text-only model gets an explicit unverified notice and does not repeat an unsolicited picture
  for that capability. This does not mark the slides as visually seen.
- A numbered picture receives a visual receipt only when the rendered page numbers and current
  deck revision still match as it is forwarded. Missing or hidden-page mappings and stale renders
  leave the affected slides pending rather than claiming a look.
