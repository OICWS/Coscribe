# Time from the last observed path write to the final reply (shipped)

Long turns in #1539 kept checking apparently finished files. To time a chat, open
`turns.jsonl` in the state directory (desktop app data under `state`, default web
`.coscribe/state`). Find the `conversation` line by UTC `started` and `thread_id`.

## Shipped
- `file_timing` is `last_observed_path_write_to_final_reply`. It measures the interval from
  the last observed write at a path until the final reply is ready. Time from the first
  correct version to handoff is a separate metric. The recorder cannot identify the first
  correct version and stores no handoff timestamp.
- `delivered` has one entry per distinct path in successful SendUserFile results, in handoff
  order. Timing entries omit paths. A later write at the same path updates `last_change` and
  restarts the `after` counts even after handoff. Without a handoff, `candidates` lists
  surviving writes outside scratch folders in first write order. These can include
  intermediates, especially on Stop.
- Each entry gives `first_write` and `last_change` in seconds from turn start. These are
  observed write notifications or script and conversion results. Unobserved writes
  (including unchanged files sent from earlier turns) have null timings and counts.
- `after` counts subsequent tool results across the turn, including failures. `checks`
  counts CheckDocument, `renders` PreviewSlides and ConvertFile, `image_views` ViewImage,
  and `commands` Python, Node and code commands. A writing command excludes itself.
- Subtract `last_change` from `final_reply` when both are present. A path written at 10 s,
  sent at 15 s and rewritten at 22 s before a reply at 30 s gives **8 s**.
  A null `final_reply` means no final text was ready. Use `seconds` for elapsed time
  through Stop or error.
- If the workspace is inaccessible at turn end, the turn can still record its outcome
  without file timings. Draft previews close even when the record fails.

## Not verified
Live Windows sessions and paid model runs.
