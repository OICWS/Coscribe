# A tool's card holds pictures, words or a list, never JSON (shipped)

Why: an opened card showed the call's arguments and result as "name: value" lines with the raw JSON
behind a fold, which means nothing to the person reading. This is step 2 of the general tool card
(#1986, settled with the maintainer on 2026-12-25).

## Shipped
- An opened card holds one block: pictures (slide previews, an image), words (a file, a page, what a
  command printed, a sub-agent's answer) or a list (names that open, and words about them). Which one
  is a word in the tool's row of `frontend/src/lib/toolCallTitles.ts`; `chatlog/toolCard.ts` reads the
  saved result and `chatlog/ToolCardBody.tsx` draws the three.
- 117 tools have no block: their line is the title alone and doesn't open, unless the call failed,
  and then it opens to the error.
- A connector's tool is read by the shape of its answer: records with a title are a list, words are
  words, and ids, codes or JSON cut in the middle show nothing.
- A script that ended with an error code, or at its time limit, says so in red. It read as finished.
- The raw view, the field lines of results and three list components are gone. The card that waits
  for an approval still shows everything it asks about.
- Tried on 3,273 results of 100 tools, recorded while the repository's tests ran.

## Not verified
- The Windows desktop app, a real connector, and a screen reader.

## Follow-ups
- Reading an Office file or a PDF adds a note for the assistant after the text, and the card shows
  it. The server has to mark it before a card can leave it out.
- A command's elapsed time, the line while the model hasn't answered, and a background task's state
  are the last steps of #1986.
