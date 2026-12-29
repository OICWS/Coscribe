# Search finds what was said in a chat, not only its title (part 1 of #2081) (partly shipped)

Why: a person who remembers a word, a number or a file name from an old chat had to remember what
the chat was called. The search boxes compared titles only.

## Shipped
- The sidebar's and the Sessions page's search also list the chats that say the words, or that hold a
  file named so, attached or made. Each result has the title, the date, "Archived" where it is, and
  the words around the match. It opens the chat.
- `CheckpointConversations.search` reads the saved message files and then looks for each hit in what
  the chat shows now (`runtime_lg/chat_search.py`). Words from before a compaction are found.
  Rewound, edited, cleared and deleted ones are not, nor are those hidden with a removed folder.
- No index, no new dependency, no model call and no network request. Saving a message is unchanged.
- A chat whose file is damaged is left out and counted under the results.
- `POST /api/threads/search`: a POST, so the words searched for stay out of logged addresses.
- 500 synthetic chats (141 MB) on Linux: 0.4 to 1.0 s for the first search and 0.4 to 0.8 s after
  that; up to 1.2 s for a word that is part of the file format and hardly ever said.

## Not verified
- Windows: search time on a real disk with an antivirus. The app in a real window.

## Follow-ups
- Opening at the message found: changes `history.py` and `App.tsx`, after 49-14 (#2081).
- Asking Coscribe to search old chats is phase 2 of #2081.
- `office-agent/README.md`, "Sessions page", says a chat is searchable by title or workspace. Two open
  pull requests change that file, so the sentence waits for them.
- A message that a compaction kept and a rewind then took out still shows in the older part of the
  chat (`ConversationHistory._older_epoch`). The search leaves it out.
- Words with formatting between them (`**total** price`) are found one at a time, not as a phrase.
