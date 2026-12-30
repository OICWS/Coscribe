# Share Word field comparison between editing and scoring (shipped)

The app and preservation scorer now read Word fields through the same independent
package, following decisions 0069 and 0084.

## Shipped

- The coscribe-docx engine compares paragraphs, formatting, section references,
  header and footer dependencies, styles and numbering from package bytes.
- The app still edits paragraphs, handles tracked changes, checks planned values
  and publishes the verified bytes. Benchmark-specific checks stay in the scorer.

## Not verified

Desktop Word and live models.

## Follow-ups

The local MCP adapter is a separate step under #1275.
