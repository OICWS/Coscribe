# A readable start for a new text box (shipped)

Adding text to a navy cover could put black letters over the existing
title. The first edit then raised both a contrast warning and an overlap
warning (#2083).

## Shipped

- When the slide has a solid hex background, use the same contrast check
  as the New slide dialog. Leave readable inherited colours alone.
- Try the middle and nearby clear spots on the slide for the initial
  text box. Keep the ordinary insertion on a crowded page. Existing
  objects never move and the new box keeps its fixed coordinates.
- The screenshots under docs/log/screenshots show adding “2026 Q3”
  on the same navy cover before and after the change.

## Not verified

- Windows desktop shell. PowerPoint file handling is unchanged.
