# Removed slides leave the file, and photos stand upright (shipped)

## Why

A slide taken out of a template or a deck stayed in the file, with all its
text, when a button on another slide or a custom show still named it. A
phone photo stored on its side was put on a slide lying down, and
MeasurePicture gave positions for the picture as stored, not as seen.

## Shipped

- `coscribe_pptx.slide_removal` is the one way a slide is removed.
  WritePresentation, FillTemplate, a build on a template and DeleteSlide
  use it. It takes off the links that open the slide, its places in custom
  shows and sections, and the list of slide titles in the document
  properties. A custom show left empty goes, with what opened it.
- A use it can't take out, such as a slide zoom, is refused before
  anything changes, and the message says what to remove first.
- A deck made from a template no longer carries the template's titles and
  small preview picture.
- `coscribe_ooxml.upright_picture` turns the pixels of a photo that says
  which way up it is. Slides, slide backgrounds, replaced pictures and
  Word files use it. The file it came from is not changed.
- MeasurePicture measures the photo as ViewImage shows it.
- A notes page without a text box no longer stops the slide preview.
- `zh-Hant-TW`, `zh-Hans-CN` and similar tags give the same Word fonts and
  proofing language as `zh-TW` and `zh-CN`.

## Not verified

Real PowerPoint and Word on Windows.
