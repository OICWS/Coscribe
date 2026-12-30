# Template-backed slides in the card (#1359)

## What and why

The card refused every template slide because converting its SVG to a section used to discard the template. Both source formats now start from the same layout and example slide. The editor paints inherited artwork as a read-only background. Only the slide's own objects enter the edit list. The panel checks the binding and rebuilds with the verified template, including on undo. Standalone conversion and unverified template builds remain guarded.

## How it was checked

Fails before: both new card tests stopped at TemplateEdit on main. All three template matrix cells now pass at 960×720, 1280×720 and 1600×900. A text and fill edit kept the panel and logo XML and image bytes intact. Undo restored the exact SVG. Changing the template or its selector left the file tree untouched. The comparison only runs on bound sources, where main refused the edit.
