# A Doc keeps its pictures, comments and meaning (shipped)

Why: A renamed, copied or replaced Doc could lose its pictures or show the comments of the document
it replaced, and one edit in the editor could rewrite a block without its heading level, its link
or its picture's address.

## Shipped
- Rename and duplicate find a Doc's own pictures from the parsed text, in any spelling of the
  folder name (spaces, parentheses, percent signs). CopyFile brings the pictures along and leaves
  the comments and versions with the original.
- A document that replaces a Doc no longer takes over its comments, versions or pictures. A Doc is
  not moved onto a folder that another Doc left behind.
- The editor shows heading levels 4 to 6, links defined elsewhere in the Doc and character
  references, and writes them back with the same meaning. A block it would write back with another
  meaning is shown, and edited, as its source.
- Apply in the link window without a change leaves the link as it was.
- A chart in the editor refuses the same unclear numbers as the Word export.

## Not verified
- The Windows desktop app.

## Follow-ups
- None.
