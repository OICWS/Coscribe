# A negative bar keeps the colour of its series

Item V10 of #1341 (batch 47), bug 389 in #1898.

PowerPoint 16 on Windows draws a negative bar white with a black outline when the file leaves out
`invertIfNegative`, and the libraries that write the charts we add to slides, workbooks and Word
documents leave it out. Excel and Word were not opened. The charts these
tools add now say that a bar is not inverted, as charts on built pages already did. A chart that is
already in a file is left as it is.
