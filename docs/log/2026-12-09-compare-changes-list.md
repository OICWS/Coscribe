# CompareDocuments' changes as a list in the chat (shipped)

Why: part 2 of #1302. CompareDocuments' result showed as raw JSON in its tool row, so a person
could not see what changed between two versions, or go to it, without reading the model's reply.

## Shipped
- `frontend/src/components/chatlog/compareReport.ts` reads the result (counts, changes, the
  number not listed); `CompareChanges.tsx` lists each change led by its place, as CheckDocument's
  findings are, with the earlier text struck through above the later one. A slide or cell is a
  button that opens the file's preview there: the earlier file for a removed item (its place is
  in that file), the later one otherwise. A Word paragraph or table row has no viewer place and
  shows as plain text. `ToolRuns.tsx` shows it for a CompareDocuments row, the raw result folded
  below.
- Checked live on DeepSeek (one turn comparing two four-slide decks): the row listed two changed
  slides, a removed and an added slide 3, and "Slide 3" on the removed one opened `pitch-v1.pptx`
  at slide 3 ([screenshot](screenshots/2026-12-09-compare-changes-list.png)).

## Not verified
- The desktop app on Windows; the panel and the buttons are the same components as in the
  browser.
