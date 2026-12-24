# CheckDocument names headers and footers that Word can't read (shipped)

Why: row V2 of batch 47 and #1890. `CheckDocument` passed a file that Word called unreadable.

## Shipped
- A part declared twice in `[Content_Types].xml` is an error, in Word, Excel and PowerPoint files.
- In a Word file, so are a header or footer declared as another kind of part, and two of one kind
  and type in one section, each with the part or section. A first, an even and a default header
  side by side stay right, and so does one part used by several sections.
- The bar charts of `AddDocumentChart` have positive axis numbers, as the schema asks. Their five
  lines are off the list of known faults.

## Not verified
Opened in Word itself: row V3 of the batch does that.
