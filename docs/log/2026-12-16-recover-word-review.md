# [tools] Prove a refused Word review survives chat restart (#1264)

## Shipped

The existing SQLite checkpoint already retains the rejected tool arguments. Reopen the app with an empty model script, recover the original text and target from chat A, then use those recovered arguments after a fresh read and a second approval. No new draft store or production change is needed.

## Checked

13 selected chat and Office revision tests passed. A peer saves during approval. The refusal preserves the peer bytes, chat B cannot see the proposal, and the reopened chat leaves the file untouched until explicit approval. Reopening the final DOCX confirms both paragraphs and both comments. Ruff passed.

## Not verified

Scripted model and real web sockets, without a desktop Word session.
