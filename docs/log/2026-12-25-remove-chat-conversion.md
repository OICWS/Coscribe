# Stop converting the chat database of earlier versions (shipped)

Why: Collins, 2026-12-25: Coscribe is still in testing, so chats from earlier versions need no
support (#1922). The converter was the largest part of opening the chat store.

## Shipped
- `open_chat_store` takes the state directory and opens `chats/` directly. A
  `runtime_lg_checkpoints.sqlite` directly in the state directory is neither read nor deleted, and
  its chats no longer appear. A store that an earlier build finished converting opens as before.
- Preview clean-up and the upload list no longer hold back because of that file. The Storage page
  counts it under "Other".
- See [decision 0096](../decisions/0096-chat-messages.md).
- What an earlier build left unconverted, one damaged chat or an interrupted conversion, stays only
  in the old file.

## Not verified
- The packaged Windows app with this change.
