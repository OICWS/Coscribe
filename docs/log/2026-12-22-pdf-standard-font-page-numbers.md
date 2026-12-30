# Renumber printed PDF pages when a standard Type 1 font omits its encoding

A PDF can use the built-in Helvetica, Courier or Times family without a font descriptor or an
explicit encoding. After a page move, the PDF editor used to leave its printed page numbers in
their old order without a warning. The running-text reader now recognizes printable characters
in StandardEncoding for those predefined faces. It does not guess when a font has a descriptor,
an unknown encoding, a custom name, or uses Symbol or ZapfDingbats.

Author check: the explicit-encoding and implicit-encoding inputs had identical rendered pages.
After a move, Poppler read Page 1/2/3 when renumbering was requested, and Page 3/1/2 when
renumbering was disabled. The original source was unchanged. No native desktop save was tested.

The added character coverage must not turn a shipment or invoice ID into a page number.
Automatic renumbering now looks for one distinguishable printed folio such as `Page 2`,
`Page 2 of 4`, or `第2页` at either edge. A bare number or another wording is not guessed:
when a recurring numbered margin is ambiguous, the pages still move, the numbers stay as
printed, and the EditPdf result says automatic renumbering was skipped. An explicit
`running_text` template remains available; `renumber: false` keeps the printed text.
