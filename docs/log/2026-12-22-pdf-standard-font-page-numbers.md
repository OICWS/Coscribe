# Renumber printed PDF pages when a standard Type 1 font omits its encoding

A PDF can use the built-in Helvetica, Courier or Times family without a font descriptor or an
explicit encoding. After a page move, the PDF editor used to leave its printed page numbers in
their old order without a warning. The running-text reader now recognizes printable characters
in StandardEncoding for those predefined faces. It does not guess when a font has a descriptor,
an unknown encoding, a custom name, or uses Symbol or ZapfDingbats.

Author check: the explicit-encoding and implicit-encoding inputs had identical rendered pages.
After a move, Poppler read Page 1/2/3 when renumbering was requested, and Page 3/1/2 when
renumbering was disabled. The original source was unchanged. No native desktop save was tested.
