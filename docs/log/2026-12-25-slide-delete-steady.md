# Deleting an object no longer flashes the slide or moves the others (shipped)

Why: the maintainer saw the slide flash when he deleted an object, and the others shift (#1382, report of
2026-12-25). The first deletion swapped the slide's picture for the editor's own drawing of the whole slide.

## Shipped
- A deletion opens a window over the deleted object only, as typing already does. The rest of the slide stays
  the same picture until the one without the object has loaded.
- The picture of a slide converted at its first edit starts each text where the SVG page did. It drew them up
  to 2 px of a 1280 px page to the left, because the compiler's text frames are a little wider than their text.
  On a test page, nothing outside the deleted object differs by a pixel in the server's two pictures. The
  conversion and the .pptx are the same as before (decision 0016).
- Where a slide has a container, the other objects keep their own pictures after a deletion.
- The thumbnails keep their pictures through a save. They were built again, empty, for every new version.

## Not verified
- The desktop app on Windows, and the drawing next to real PowerPoint.

## Follow-ups
- Moving or resizing an object still shows the editor's drawing of the whole slide.
