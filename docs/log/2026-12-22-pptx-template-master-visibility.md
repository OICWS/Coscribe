# Slide preview honours a template's hidden master shapes

The Slides panel showed master artwork that a saved slide or layout had hidden
when its OOXML used `showMasterSp="false"`. Interpret it just like `"0"`. This
only changes the preview; it does not edit the slide, template or exported deck.

Author checks covered slide and layout flags (`false`, `0`, `true`, `1` and
absent), keeping each level's existing visibility rules and the page's own
artwork. The panel SVG also rasterised with the expected master, layout and
page colours. Native PowerPoint was not tested.
