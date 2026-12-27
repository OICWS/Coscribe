# A file another chat mentions stays protected after that chat is trimmed (shipped)

Why: the review of #1922 stage A found that since #1785 and #1915, trimming a chat deletes the
`writes` rows that `chat_files.named_elsewhere` scanned. A file that another chat only named in
its text could then be offered for the Recycle Bin when a chat was deleted. Recorded under Bug 51
in #1609.

## Shipped
- `conversation/chat_files.py`: `named_elsewhere` reads the other chats' checkpoints as well as
  their writes. Trimming keeps every message in some checkpoint it keeps (the latest, its parent
  and the last before each removal), so a name stays visible after a trim.
- Test: `tests/web/test_thread_files.py::test_a_file_a_trimmed_chat_mentioned_is_still_seen`
  fails without the change.

## Follow-ups
- None.
