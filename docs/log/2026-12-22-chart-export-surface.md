# Keep the visible chart background when exporting (shipped)

Why: A dark spreadsheet chart exported pale legend text on a transparent background. Its own HTML snapshot opened on white with an almost invisible legend.

## Shipped
- Read the spreadsheet chart's background from its figure so the downloaded HTML, SVG and PNG keep the surface the user saw.
- Other visuals keep their existing surface selection. An explicitly transparent chart remains transparent.

## Not verified
- Native Windows and individual third-party Office image importers.

## Follow-ups
- None.
