# Lists, headings and tables go into any Word document (shipped)

Why: Bug 387, row V2 of batch 47. Word leaves the built-in styles nobody used out of a file, and
the writer asked for "List Bullet" and "Table Grid" by name, so `WriteDocument` with a template and
`EditDocumentStructure` stopped at the first list in all 20 real documents of the edit tests.

## Shipped
- `_named_styles.py` finds or adds every style the writer names: List Bullet, List Number, heading
  1 to 3, Table Grid and Normal.
- The document's own style comes first and is never changed: by its built-in name or alias, a list
  style under a name in another language that has the right marker, a style with the heading's
  outline level.
- A list style that is added copies the numbering, indent and base style of the lists the document
  already has. Without one it hangs as Word's own does.
- A new numbered list has a definition of its own, so a list further down keeps its numbers. Before,
  the items after an inserted list went on counting from it.
- A list style without a marker keeps its look, and its paragraphs get a numbering of their own.
- A heading style that is added takes the face and colour of the document's nearest heading.
- The save check lets the added definitions through by name, never a change to an existing one.

## Checked
The 20 real documents, as a template for all and with an insert, plain and tracked, for the 15
that have a paragraph to insert after: all written, no fault in Microsoft's schema check, and three
looked at in LibreOffice.

## Known limits
- A document with no style part at all is still refused by `EditDocumentStructure`, as before.
- Not opened in the real Word; row V3 does that.
