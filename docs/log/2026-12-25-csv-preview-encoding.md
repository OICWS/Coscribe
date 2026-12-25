# The Files panel shows a CSV saved on a Chinese system (shipped)

Why: Bug 370 of #1898. Excel on a Chinese system saves a CSV as GBK. The Files panel read it as
UTF-8, so 苏州 and 杭州 both became the same replacement marks, while Read and the CSV import
showed them right.

## Shipped
- A CSV or TSV in GBK or GB18030 shows its own characters, as a table and as source. The server
  converts it for the page with the reader the CSV import uses: UTF-8 first, then GB18030.
- The file is not changed. Downloading or opening it still gives its own bytes.
- A CSV whose bytes are text in neither encoding says it has no preview, not a guess at one.

## Why not in the browser
A browser's GB18030 is not the one Python reads files with. It shows `ḿ` as another character.

## Not verified
- The Windows desktop app, and a CSV saved by Excel itself.
