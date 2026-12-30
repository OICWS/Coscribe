# Show the slide formatting bar in the selected language

A Chinese reader selecting “Q3” in the model report still saw “Lead” and
five English style names. The page editor also announced “Bold” and
“Text colour” in English (#2083).

## Shipped

- Use the Slides translations for the bar, the compact menu and the
  colour picker. Look up each label on render, including open menus.
- Keep the editor’s existing style names and formatting commands as
  internal values. A click on “正文” still selects the Body style.
- The screenshots in `docs/log/screenshots/2083-format-language-{before,after}.png`
  show the same title and range on the first slide of the Q3 report.

## Not verified

- Desktop screen readers on Windows or macOS.
