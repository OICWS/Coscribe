# The notices above the message box are led by the files sent as results (shipped)

Why: a follow-up of SendUserFile (#1298, part of #1197). The reply's end showed the sent files as
its result, but the notices above the message box still listed every file the conversation made,
the newest first, so a draft or a source could stand where the result should.

## Shipped
- `lib/madeOutputs.ts`: `sentPaths(items)` reads the files SendUserFile calls sent (the latest
  call's first) and `madeOutputs(outputs, docs, sent)` puts those first, in that order, each
  marked `sent`. A sent file is offered whatever its type (a Markdown file that is no Doc, a text
  file), and a sent picture gets its own notice rather than joining the other pictures. A file
  of another folder is matched by its absolute path, which is how SendUserFile names it.
- The notice of a sent file says "Result" before its kind ("Result · Word").
- `chatNotices.ts` hands the conversation's sent files to the notices; `FileCards.tsx` reads a
  SendUserFile result with the same `sentInResult`.
- Checked live on DeepSeek: asked for a CSV and a Word report built from it, "the CSV is only
  your source", the model sent the report; its notice reads "Result · Word" next to the message
  box, with the CSV behind "Show 1 more"
  ([screenshot](screenshots/2026-12-10-sent-files-lead-notices.png)).
- Tests: `src/lib/madeOutputs.test.ts` (reading the sent files, their order and marking, a file of
  another folder).

## Not verified
- On Windows, opening a sent file of an extra folder from its notice.

## Follow-ups
- A sent file the conversation neither made nor changed (an existing file handed over as is) is
  not among the outputs, so it has no notice.
- Seen in the live run, not caused by this change: a reply with two dollar amounts on a line
  ("$619,900 … $401,300") rendered the text between them as math, since `Markdown.tsx` enables
  `remark-math`'s single-dollar inline math.
