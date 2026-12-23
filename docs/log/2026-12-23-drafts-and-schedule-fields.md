# What a person typed or chose outlives a late or failed answer (shipped)

Why: many boxes and forms took the server's answer over what was typed since, dropped a text whose
save failed, or left out a schedule field they could not show (Batch 45 R4 in #1341, bugs in #1609).

## Shipped
- One rule for a text the server keeps (`lib/serverDraft.ts`: a task's notes and description) and
  one for a text sent once (`lib/useSentText.ts`: Doc and slide comments and replies). Nothing is
  saved before the first load, a late answer never replaces what is typed, a failed save keeps it.
- The task form keeps every field of every schedule kind: "Once" with its date, the hourly minute,
  a later start date, the monthly day. It sends the schedule only when the person changed it.
- The message box waits for files still uploading and says so. Editing or rewinding a message keeps
  its own pictures and files, and rewind waits while the box holds a draft.
- /fork and Run now open their page only for a person who is still where they asked; /fork, /clear
  and Run now say why they failed.
- Failed reads can be tried again: an Excel tab, a file search, the conversation's connection. A
  conversation still reading its history says so instead of offering a retry.
- After /compact the context ring shows an estimate, marked "≈", until the next reply.
- A Doc comment follows its paragraph when another window moved it, or is refused.
- Letters typed while a slide's table or text opens all reach it. A canvas note is saved when the
  blank canvas is pressed. Markdown export waits for the pending save. Pins from two windows are
  both kept. Plan comments belong to one conversation's plan.

## Not verified
- The desktop app on Windows: checked in Chromium only.

## Follow-ups
- Bug 61: a long history is still read whole before the conversation shows.
- Notes a run rewrites while the person edits them: the later save wins.
