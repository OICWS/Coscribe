# Show differences beyond the comparison excerpt (shipped)

A comparison could show the start of a changed slide without telling the reader
that more text differed beyond the excerpt. [Bug 403](https://github.com/OICWS/Coscribe/issues/1898#issuecomment-8081414028)
reproduced this with two changes on the same slide.

## Shipped

- The chat card shows one notice in English or Simplified Chinese when
  `CompareDocuments` reports a further difference in the omitted text.
- The sample still counts as one changed slide. The link still targets slide 1
  of the later deck. A short comparison keeps its two complete lines.

## Not verified

- The browser check recorded the viewer request. It did not open the native
  Windows viewer.

## Follow-ups

None.
