# Time from file writes to the final reply (shipped)

Long turns in #1539 kept checking apparently finished files. To time a chat, open
`turns.jsonl` in the state directory (desktop app data under `state`, default web
`.coscribe/state`). Find the `conversation` line by UTC `started` and `thread_id`.

## Shipped
- `delivered` lists unique successful SendUserFile results in handoff order without paths.
  Without a handoff, `candidates` lists surviving writes outside scratch folders in first
  write order. These can include intermediates, especially on Stop.
- Each entry gives `first_write` and `last_change` in seconds from turn start. These are
  observed write notifications or script and conversion results. Unobserved writes
  (including unchanged files sent from earlier turns) have null timings and counts.
- `after` counts subsequent tool results across the turn, including failures. `checks`
  counts CheckDocument, `renders` PreviewSlides and ConvertFile, `image_views` ViewImage,
  and `commands` Python, Node and code commands. A writing command excludes itself.
- Subtract `last_change` from the line's `final_reply` (when the finished text was ready).
  If null, no final text was ready. Use `seconds` for elapsed time through Stop or error.

## Not verified
Live Windows sessions and paid model runs.
