# Vendored file: `tracks.py`

`tracks.py`'s text matching and its accept and reject are vendored from
[`SecurityRonin/docx-mcp`](https://github.com/SecurityRonin/docx-mcp),
pinned to commit `9c0c0b7694d8123e82fe6b7c480899890dca0695` (2026-07-29).
MIT-licensed -- the full license text is `LICENSE.docx-mcp` in this
directory (copied unmodified from that repository's own `LICENSE`).

## Why this file, and not the rest of the project

`docx-mcp` is a ~13,000-line, ~40-mixin MCP server built around its own
document lifecycle (`docx_mcp/document/base.py`'s `BaseMixin`: unzip a
`.docx` into a temp dir, parse every XML part, track which parts were
touched, repack on save, plus zip-bomb/zip-slip protection, auto-repair,
and versioned `.bak` files). Adopting that whole system would mean running
a second, parallel document-lifecycle architecture alongside coscribe's
own (`python-docx`'s own open/mutate-in-memory/`save()`, which
`WriteDocument` already uses) -- out of scope for what this vendoring is for.

`tracks.py` (the `TracksMixin` class) is the one piece worth taking as-is:
real, hard-won track-changes logic --- cascading context-anchored fuzzy
text matching (exact → context_before → context_after → doc-global
uniqueness).
Reading its actual import graph, it depends on exactly three names from
`base.py` (the `W` namespace constant, `_now_iso`, `_preserve`) -- not the
lifecycle machinery -- so those three are extracted into `_constants.py`
(copied, not summarized) instead of vendoring `base.py` in full.

What `TracksMixin` uses on `self` (`_require`, `_find_para`, `_mark`, `plans`) is coscribe's own small adapter (`office/docx/_xml.py`'s
`_TrackedDocxHost`), wrapping an already-open `python-docx` `Document` instead
of docx-mcp's unzip/repack lifecycle. `_find_para` and `_next_markup_id` never
read `self` in the original, so they are plain functions in `_constants.py`.

## What was changed

- **Reading a paragraph and writing a change are no longer upstream's.** Upstream read only
  `w:t` in direct runs, so tabs, breaks and fields were invisible, and rebuilt whole runs from
  that text, which lost or moved whatever else they held. `coscribe_docx.read_paragraph` now says
  what characters a paragraph shows and where each is stored, and `spans.py` (ours, not vendored)
  makes the change there. `insert_text`, `delete_text` and `replace_text` keep upstream's names
  and arguments; upstream's `position` argument and `get_body_text` are gone.
- `_norm` maps each character of a case-fold expansion back to its original character, and
  `_resolve` refuses a match that would split one.
- `_find_in_norm` lets a match and its context share the whitespace between them. A match
  in text an edit can change goes before one in a field's value (`_is_fixed`).
- `_constants.py` holds `W`, `W14`, `_now_iso`, `_preserve`, `_find_para` and `_next_markup_id`
  from `docx_mcp/document/base.py` at the same pinned commit. `unused_ids` is ours: it looks
  at every ID in the document, not at six kinds of markup.
- `accept_changes` and `reject_changes` are gone. They removed the mark on a table row or a
  paragraph end and left what it marked, and saw only the body: `office/docx/_tracked.py`
  settles changes instead.
