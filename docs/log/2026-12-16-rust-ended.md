# The runtime documents say the Rust trial ended (shipped)

Why: `docs/office-runtime.md` (stage 5) and `docs/office-runtime-validation.md` still described a
Rust host as the next step after Collins ended the Rust trial on 2026-12-16 (#1384, #1483's results).

## Shipped

- Decision [0079](../decisions/0079-the-office-runtime-host-stays-in-python.md): the owner stays in
  Python; only a measured, compute-heavy component with a stable interface may move to Rust, on its
  own evidence. It narrows 0077, whose status and index row say so.
- `docs/office-runtime.md` stage 5 and its closing paragraph, and `docs/office-runtime-validation.md`
  (the host question, the paired trial, "before switching owners") say the same and name #1488 as
  the next runtime work.

## Not verified

Documents only; no code or measurement changed.

## Follow-ups

None.
