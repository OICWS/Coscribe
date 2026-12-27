# Word review preserves separate comments and tracks inserted paragraph ends (shipped)

Classic comments could appear as replies and lose their anchors. Rejecting a
tracked insertion between paragraphs could leave an extra blank line.

## Shipped
- ReadDocumentReview keeps each classic comment with its own anchor.
  CheckDocument includes both unresolved comments in the two-comment case.
- Newly inserted paragraphs with tracked runs also have a separate revision
  for the paragraph end. Rejecting the full insertion restores the original
  body in the tested middle-paragraph cases. An existing blank paragraph and
  a second author's pending changes stay in place.
- ReadDocumentReview lists the inserted text before its paragraph end so
  a reviewer can reject the changes in the order shown. EditDocumentReview
  still runs the requested operations in order and refuses unsafe joins.
- Acceptance keeps the inserted text, style and hyperlink. The existing rules
  for required final paragraphs and table spacers still apply.

## Not verified
- Opening the documents in Word on Windows.
