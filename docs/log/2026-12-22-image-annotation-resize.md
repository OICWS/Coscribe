# Keep attachment marks on their image positions

Resizing the window between drawing a mark and saving an attachment displaced
and enlarged the mark in the exported JPEG. Keep a stable coordinate space
for the fitted attachment, convert pointer positions and the displayed
overlay to that space, and export from it. The original image is not changed.
The separately stretched browser-panel capture keeps its existing behavior.
