# A Doc is exported from its parsed blocks (shipped)

Why: The Word export wrote a Doc's blocks as markdown with markers in it and parsed that again with
a smaller parser, so each kind of content was lost or changed in some place: a link with
parentheses, a list that starts at seven, HTML in a quote, code in a list item, text that looked
like a marker. Lines were also split where Markdown does not split them, so an edit could land on
the wrong block.

## Shipped
- One parser (`tools/_doc_marker.py`) reads a Doc for its blocks, export, checks and pictures. The
  export hands Word the parsed blocks (`office/doc_body.py`), and nothing in the Doc's own words is
  read as a marker, a directive or markdown a second time.
- A line ends only at LF, CRLF or CR. U+2028, U+0085 and a form feed are text.
- Any set of blocks can be deleted in one save, the last ones included.
- A chart number with an unclear comma (`12,5`) is refused with the cell named, and the Word file
  then shows the chart's title and its table as written. A chart type counts in any case.
- A picture that was cut short is refused when it is added.
- An outline for slides starts a new slide at each `---` line with any line ending, and a heading
  below the slide's title is kept as a bold line.

## Not verified
- The Word files were read back with python-docx, not opened in Microsoft Word.

## Follow-ups
- The second half (rename, copy and replace of a Doc, and what the editor writes back) is its own PR.
