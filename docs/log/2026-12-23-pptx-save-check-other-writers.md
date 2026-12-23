# PowerPoint edits save in files that another program wrote (shipped)

Why: the save check refused an edit when the original only looked different from what our library
writes: folder entries in the package, line breaks between XML elements, type declarations that no
part uses, or link targets spelled from the package root. Libraries that generate decks write such
files, so every native edit of one was refused.

## Shipped
- `EditScope` compares what these say: the type each part resolves to, the part each link leads to,
  and the elements without the layout between them.
- Still refused: a space or line break inside text, a retargeted link, a part whose type changed, a
  new declaration, a folder entry that holds bytes. Custom XML keeps every space.
- A receipt no longer names a shape whose XML was only laid out anew. Editing a SmartArt node names
  the diagram's data part, where the text is.

## Not verified
- The saved decks in PowerPoint on Windows.
