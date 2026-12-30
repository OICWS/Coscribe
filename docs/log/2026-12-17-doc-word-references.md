# Keep link destinations and HTML text in Word downloads (shipped)

The Doc exporter processed blocks in isolation. A link could lose its
destination when its definition was in another block. HTML blocks disappeared.

## Shipped

The exporter resolves references across the Doc and passes the targets to
the Word hyperlink writer. It keeps HTML block text as literal Word text
with breaks between paragraphs and at line breaks. The regression opens
the resulting Word file and checks both the text and the link relationships.

## Not verified

Desktop Word rendering and visual parity with PDF. CheckDocument still
withholds the page estimate for these blocks.
