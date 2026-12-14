# Slides input while data is in flight (#1359)

A double-click in preview can arrive before the server has returned the objects under
the pointer. Keep the latest gesture in slide coordinates and replay it once the editor
has its boxes. A later press replaces the gesture. Changing slide or revision unmounts it.

The picture picker, paste and drop use the same slide-scoped upload queue. An image takes
precedence over accompanying text inside the slide. Finish typing first and keep a local
preview until the server supplies the drawing. Navigation cancels the insertion even
if the server already received the file. Unreferenced uploads may remain in assets.

The editor ignores a stale layout response after a newer local change. A version conflict
invalidates queued writes until the editor has read the server's version again.

## Verification

Playwright covers delayed parts, mixed clipboard data while typing, dropping a second
image and switching slides while the picker upload is in flight. The tests use a local
model stub. Native Windows clipboard integration remains unverified.

All 20 Slides specs passed in Chromium with the server from the combined #1361 and
#1362 tree. With a 900 ms parts delay, the first double-click focused the editor.
The two ship icons, rectangle and circle stayed visible during typing and after save.
