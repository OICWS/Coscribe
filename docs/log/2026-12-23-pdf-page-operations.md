# What belongs to a PDF page goes with it (shipped)

Why: `EditPdf` moved, inserted and removed pages and left what names them behind, so a label, a
layer or the opening page then belonged to another page or to none. Text edits also reached text they
did not name. Bugs 92, 108, 122, 133, 213, 216, 227, 234, 242, 258 and 276 of #1609 and 375 of #1898.

## Shipped
- Reader page labels stay with their page through moves and inserts. An inserted page brings the
  label it had. A file whose labels only count the pages goes on counting.
- The file opens at the same page, also when it names that page by number. When that page is
  removed the file opens at its start, and the receipt says so. When opening it also runs other
  steps, the change is refused.
- An inserted page shows and hides the same layers as in its own file. Layers with another intent than
  viewing are refused.
- `2-` and a page listed twice in a move are refused.
- A page label is matched only where its words and number read on, on one line. A header that would lie
  outside a smaller page is reported, not copied.
- Text inside a form the page draws is repaired like the page's own. A radical stays when its
  typeface also draws the ideograph, or when the file writes the ideograph out beside a shared
  glyph (`/ActualText`), as Cairo and today's Chrome do.
- `WritePdf` continues a table row taller than a page on the next one.
- The page check compares what drawings look like, not only their size. A visible shape in the body
  is content even when every page repeats it; rules, frames, stripes and banners are not. It measures
  the words after an emoji where they are.

## Not verified
- Opening the results in Acrobat or another reader on Windows.

## Known limits
- A document that writes a radical and says nowhere how it writes the ideograph still has it
  repaired: the file does not say which of the two was meant.
- Where one file of an edit writes an ideograph out, its radical is left alone in the others too.

## Follow-ups
- Tags and alternative text of inserted pages (Bug 342) come in the second part of this item.
