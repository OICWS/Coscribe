# Every tool's card says what the tool did (shipped)

Why: 61 of the 151 tools whose calls show as a card were titled with their own id, such as
`EditSlideText` or `Click`. This is step 1 of the general tool card (#1986, settled with the
maintainer on 2026-12-25).

## Shipped
- One table, `frontend/src/lib/toolCallTitles.ts`, with a row for each built-in tool, and its phrases
  in English and Chinese in `locales/*/toolTitles.json`. It replaces about 100 title functions and a
  list of verbs in `transcriptGrouping.ts`. A test fails on a built-in tool without a row.
- What a title names is found by one rule for every tool: the file, else the query, address,
  description or name in the call. So the slide and chart tools now name the file they changed.
- A connector's tool reads "Used Notion: Search" instead of `notion_search`.
- A failed call says so in English too ("Failed to change text in Q4.pptx"). It was the finished
  title in red.
- A refused action is one row, "Not allowed to change text in Q4.pptx", and a folded group says the
  same. It read "Edited Q4.pptx (1 failed)" and showed a second, failed row (found by dots).
- A folded group says a repeated action once ("Clicked on the page, and 2 more actions").

## Not verified
- The Windows desktop app and a real connector.

## Follow-ups
- After a reload a refused action reads as a failed one: the saved history keeps the error, not who
  said no. The server has to send it, after #1926.
- What a card shows when opened is step 2 of #1986. This change leaves it as it is.
