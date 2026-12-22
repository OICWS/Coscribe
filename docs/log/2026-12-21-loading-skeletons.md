# A new session opens with no loading flash; content on its way shows a skeleton (shipped)

Why: clicking New session showed "Loading conversation…" for a moment, every time, and the bar
pushed the page down and back. The page already knew a new session is empty (#1194 left the
bar on for every conversation until its history arrived). Lists and previews said "Loading…" or,
worse, "No sessions yet." before the first list arrived.

## Shipped
- `ConversationConnection.tsx` draws no visible bar for an ordinary wait; screen readers still
  hear "Loading conversation…". The retry bar from #1194 still appears after 5 s or while
  reconnecting, and sends still wait for the history.
- An existing conversation shows a conversation-shaped skeleton (`ChatLog`'s `loading`) until
  its history arrives; a new one shows its empty page at once.
- The new-session greeting keeps one line of height while the name loads, and remembers the
  name, so a later New session greets at once (a name changed in Settings re-picks the line when
  it arrives).
- `components/Skeleton.tsx`: `Skeleton`, `SkeletonBar`, `ListSkeleton`, `DocumentSkeleton`,
  `ConversationSkeleton`. Each waits 200 ms before it draws, so a fast load shows nothing.
- Skeletons replace "Loading…" in the sidebar list and the Sessions page (which no longer say
  "No sessions yet." before the list arrives), the Files panel, file previews (PDF, Word, Excel,
  PowerPoint, text), the Doc panel, slide previews, the Artifacts page, and the Settings lists
  that use `FetchRetry`, Capabilities and Workspaces.
- `tests/e2e/loading-states.spec.ts` checks both conversation cases in a browser.

## Not verified
- Screenshots: this cloud environment can't download a browser.
- The desktop app on Windows.

## Follow-ups
- Smaller inline waits still say "Loading…": earlier messages at the top of a chat, a folder
  opening in the file tree, Settings Activity, a skill's or plugin's detail, the workbook preview.
