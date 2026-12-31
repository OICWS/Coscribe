# Search and read an exact historical message (#2081, 49-32) (partly shipped)

Why: A chat can contain several decisions about the same subject. A caller needs
the original wording and nearby messages even when a summary has replaced them
in the active context.

## Shipped
- `CheckpointConversations.retrieval` reuses the sidebar's direct scan. It searches
  visible originals in eligible conversations, including only the folded portion
  of the current chat. It masks saved secrets before matching and displaying text.
  File hits carry a name and a reference to the request in the same turn.
- Queries take 2 to 200 characters and pages default to 5 hits, up to 10.
  Search rechecks access, visibility and content, then counts verified hits for
  the offset and looks for one extra hit before reporting `more`. Each page reads
  the current history, so later changes can reorder subsequent pages.
- Exact reads check the chat generation, unique message ID and content digest.
  A slice has up to 2,000 characters and can include up to two neighbors on each
  side, with hidden gaps marked. A stale reference gives `invalid_reference`
  without a reason or replacement. A concurrent save prompts one fresh read.
  Continued changes give `temporarily_unavailable` on read and count once under
  `unchecked` in search, separately from damaged chats under `unreadable`.
- Missing archive metadata is normal for new chats. If existing metadata cannot
  be read or parsed, or its archive flag is malformed, the shared eligibility
  check treats that chat as archived. `ListConversations` omits it,
  `ReadConversation` and `SendToConversation` refuse it, and no message is queued.
  The user's own sidebar search can still find archived chats.
- The 52 synthetic cases in `office-agent/tests/test_message_retrieval.py` map
  to the following checks. The save and pagination regressions are additional.

  | Cases | Test | Evidence |
  | --- | --- | --- |
  | U01–U17 | `test_display_and_message_search` | Literal Chinese and mixed text, files, order, chat filter, damaged chats and query bounds |
  | J01–J13 | `test_reference_lifetime` | Append, edits, rewind, deletion and reuse, withdrawal, compaction, clear, archive and neighbors |
  | P01–P15 | `test_approved_scope` | Eligible sources, self history, visible originals, masking and access rechecks |
  | N01–N07 | `test_evidence_for_followups` | Which evidence remains for a follow-up, including conflicting summaries and changed decisions |

## Not verified
- Windows first-search time on native storage and a live desktop session.
- Model behavior. The service has no model or tool entry point.

## Follow-ups
- Opening the exact result in the UI waits for the history handoff after 49-14.
- Model access needs separate review under decision 0023 and its prerequisites.
  Before that integration merges, verify a first search within one second on
  Windows (#2024) or obtain a new performance decision.
