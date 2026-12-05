# The three E2E specs red on main pass again (shipped)

Why: the nightly E2E run has been red since 2026-12-02, and every pull request that touches a spec
saw the same three failures: `artifacts.spec.ts:134`, `tool-rows.spec.ts:53` and
`workflow-agent.spec.ts:38`. In each case the app was right and the spec described an older app.

## Shipped
- `tool-rows.spec.ts`: a file search with a pattern is summarised as "Found files matching *.md"
  since #1199, not "Listed files"; the spec calls the tool by its id now (`Glob`) and reads the
  pattern from its own line, since the header holds it too.
- `workflow-agent.spec.ts`: since the file tools took their Claude Code style ids (#1212, #1224), the
  editor's read tools are `Glob`, `FileInfo` and `Read`, and the menu offers `Write` (no longer
  "Write file"); the spec picks and expects those ids.
- `artifacts.spec.ts` and `helpers.ts`: since #1194 a conversation refuses a message until its
  history has arrived and keeps it in the box, and the spec typed into the new conversation a
  Docs tile opens before that. `waitForConnected` now also waits until "Loading conversation…" is
  gone, and the spec waits for it before typing.
- `doc-editor.spec.ts`: a written Doc has two "Open <name>.md" buttons once the notices above the
  message box are fetched again, the card at the end of the answer and the notice; the spec clicked
  whichever was there and failed when both were. It now clicks the card, as `chat-files.spec.ts` does.
- Locally, against the servers started as `e2e.yml` starts them: the three specs pass three times
  in a row, and the whole `SPECS` list passes.

## Not verified
- Nothing beyond the Linux run; the specs run only there.

## Follow-ups
- `App.tsx`: `runOrQueueSend` can no longer queue anything, since `onSend` refuses before history
  arrives; and Enter during "Loading conversation…" keeps the draft without saying why.
