# The slide preview shows what the file holds

Part of #1341 (batch 47, V6, preview half). Ten defects where the Slides panel, its downloads or a
check said something else than the .pptx.

- **Charts.** Stacked bars grow away from zero on both sides, so a negative value is below the
  axis (162). Shares of the whole are fractions, as the chart's own axis counts them: 100%, not
  10000% (187). Two more of the same kind: a stacked area no longer covers the one below it, and
  a bar beyond the axis's own maximum is cut off there. The panel's Legend setting reads the
  chart's style too, as the export does (308).
- **Text.** A line break in a table cell or a chart's title is one in the preview and the
  downloaded page (246). A line does not end at a no-break space, so "20 kg" stays together (224).
  Lines written as one `<text>` each become one box in the editor, as they do in the file (60).
  Making a list of a text gives every line its item, also when the break is inside bold or
  coloured words (259).
- **Where a shape is.** A title that takes only its position or only its size from the layout can
  be clicked and edited (281). The box of a shape in a flipped or turned group is where the group
  shows it (215). The panel offers no comments on imported slides, so nobody could meet this one
  yet; its text and picture edits use the same boxes.
- **Contrast check.** A gradient, a picture, a theme colour or a see-through fill has no single
  known colour. The check now skips text on it and no longer compares with the background below
  it (207). A title's fill from its layout counts as its own.

Not verified: PowerPoint on Windows. In a 100% stacked chart with negative values the preview puts
the negative shares below zero, as in a stacked chart; LibreOffice draws all of them above, and
what PowerPoint does was not checked.
