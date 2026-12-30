# Preserve body identifiers when moving PDF pages with shifted origins (shipped)

Why: Moving a page in a station manual could rewrite station numbers in the body as if they were printed page numbers (bug 76 in #1609). Shifting a valid PDF page's coordinate origin did not change its appearance but did change the running-label detector's margins.

## Shipped
- Running labels and repeated headers are located relative to the visible vertical extent of the page, the intersection of its media and crop boxes. Real page-edge numbering can still follow moved pages; body identifiers stay with their original content.

## Not verified
- Windows desktop readers or rotated-page workflows.

## Follow-ups
- None for this coordinate-origin fix.
