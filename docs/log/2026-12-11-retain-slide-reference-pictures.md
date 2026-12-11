# Keep reference pictures during the first slide-card edit (shipped)

A local picture with SVG effects or a group transform needs its original page folder when the compiler measures it. SVG-to-section conversion now uses that folder and the existing resource scope, so a text edit keeps the pictures in the editor and rebuilt deck.

The regression checks two images with different bytes, their positions in the PowerPoint file, the editor's preview parts, and the deck after undo and redo. Interactive PowerPoint on Windows was not exercised.
