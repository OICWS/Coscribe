# SendUserFile: a task's finished files shown together as its result (shipped)

Why: step 7 of #1207, the second new tool (#1298). The end of a reply guessed what a task made: a
card for every deck or document a call wrote, drafts included, and nothing for a PDF, a CSV or a
picture.

## Shipped
- `SendUserFile(paths)` (`tools/_send_user_file.py`, built with the file tools): a read-only core
  tool. It checks that each path names a file in the workspace or a readable folder and returns
  `sent` (path, name, size) and `missing`. It refuses an empty list or more than 20 files, and
  fails when none is found. The coordinator's prompt has a task whose result is a file end with
  it, naming only the final versions.
- The chat log (`chatlog/FileCards.tsx`): when a turn sent files, its end shows those cards under
  "Result", in the order given and for any file type. A PDF or CSV is labelled as such, and every
  card has the file menu (open in its program, show in folder). They take the place of the cards
  guessed from the files the turn touched. A turn that sent none, or whose send failed, keeps
  the guessed cards.

Checked live with DeepSeek (`deepseek-flash`): asked for a CSV of sales data and a Word report
built from it, "the CSV is only your source", the model checked the report and sent only it; the
reply ends with its card under "Result" (`screenshots/2026-12-08-send-user-file.png`). With the
first prompt wording it sent the CSV too, so the prompt and the tool now say a file written only
to build the result from is not sent unless asked for.

## Not verified
- On Windows: opening a sent PDF or CSV in its own program from the card.

## Follow-ups
- The notices above the message box (`madeOutputs`) led by the sent files; a sub-agent's or a
  workflow's sent files.
