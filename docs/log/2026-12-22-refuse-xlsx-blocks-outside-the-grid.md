# Keep cell writes inside the Excel worksheet

WriteCells previously verified a staged workbook containing XFE1, a column
Excel does not have. Reject an out-of-grid start, block extent, fill endpoint
or style reference while parsing the blocks, before opening the destination.
The final supported cell, XFD1048576, remains writable.
