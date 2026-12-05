# Deleting a chat can also move the files it made to the Recycle Bin (shipped)

Why: deleting a chat kept every file it made or was given, so a person who made many decks and
documents across chats had to find and delete them one by one in Artifacts or the folder (#1247).

## Shipped
- The delete dialog reads `GET /api/threads/{id}/own-files` and, when there are any, offers
  "Also move the N files this chat created or uploaded to the Recycle Bin" with the list under
  "Show files". Unchecked at first; the last choice is remembered in the browser. With none, it
  says that files in your folders are kept.
- `DELETE /api/threads/{id}?files=trash` reads the list again on the server (never paths from the
  page), moves them with `send2trash` and drops their Artifacts entries; a file that can't be
  moved stays and the chat is deleted anyway. The response lists what went.
- Offered: files the chat created (not ones it edited) and uploads under `.coscribe/uploads/`.
  A script or download must report the file in `files_created`; a first write it only lists in
  `files_written` may have been the person's file (so a connector download is not offered).
  Left out: a file another chat created, read, changed or was given (forks included), or whose
  name any other chat's stored messages mention (they outlive /compact); one changed after the
  chat last ran; on Windows one older than the chat; scratch files.
- Only the file itself goes to the Recycle Bin, not a deck's pages folder or a Doc's side folder,
  whose files were not checked one by one.
  `conversation/chat_files.py` (`ChatFiles`), route in `web/routes/threads.py`.
- `canvas_of_page` left `conversation`'s `__all__` (nothing outside the package used it), to keep
  the interface at its limit of 50 names.

## Not verified
- Windows: the Recycle Bin and the creation-time rule. Checked live on Linux with the stub model:
  two files written and one upload, all three listed and moved to the trash.

## Follow-ups
- Multi-select and a per-chat filter on the Artifacts page (in `docs/plan.md`).
- A deck's pages and a Doc's side folder stay behind when their file is trashed.
