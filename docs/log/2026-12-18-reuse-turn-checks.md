# Reuse a completed check within one turn (shipped)

In #1539, turns kept checking a shipping packet and a regional chart deck while
the files were already in the workspace.

## Shipped
- In a chat turn, repeated `CheckDocument`, `PreviewSlides` and `ConvertFile`
  calls can return the previous result with a `reuse_note` such as
  “unchanged since your check at 13:02:17 UTC”. The tools still check folder
  permissions. Reuse requires the same reader, resolved input, options and input
  bytes. Chart expectations, slide limits, conversion formats and destinations
  distinguish requests.
- The tools check SHA-256 digests of the input and any output files. A missing
  preview or conversion is regenerated. A changed source needs a fresh check.
  Conversion still refuses to overwrite an occupied destination.
- PreviewSlides also compares the selected build record, its SHA-256 and whether
  the build covers the deck. A failed layout measurement leaves images available
  and marks layout as unchecked. Only a complete result can be reused.
- Findings stay in the result. An incomplete check, skipped preview or failed
  conversion can be retried. The tool list and descriptions stay fixed.
- `turns.jsonl` counts each tool call. A reused result adds no work to the
  file's `after` counters and leaves its `last_change` alone.

## Not verified
Live Windows sessions, paid model runs and elapsed time saved on the original tasks.
