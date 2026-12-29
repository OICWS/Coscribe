# Reconnect without losing or duplicating a send (shipped)

Why: [49-11a](https://github.com/OICWS/Coscribe/issues/2102) closes the send/rejoin
data-loss cases: a dropped send could disappear from the composer, a delayed
history replay could replace or duplicate the answer, and a repeated request ID
could run the same turn twice.

## Shipped
- Reserve a fresh request ID before asynchronous model, session and connector
  preparation. Reconcile the reservation when preparation rejects, raises or
  the turn finishes. Within the live conversation session a repeated request ID
  on a new socket reports its pending/saved state; distinct IDs with equal text
  still make distinct turns.
- Serialize overlapping history snapshots and reconcile an interrupted watcher
  with the final grant-filtered saved history. A preparation finishing during
  a snapshot read cannot turn an accepted send into an apparently lost draft.
- Retain the typed draft and attachments until a matching saved receipt or
  authoritative history reconciles them. Missing request status and an older
  turn's generic task event cannot decide the new send's outcome. A truly
  unconfirmed send returns to the composer once, with a note and no automatic
  resend. A deliberately stopped input has a request-scoped terminal notice.
- An offline model failure displays a generic actionable notice on rejoin
  when the corresponding saved prompt is in the currently visible history.
- Local Linux verification: 36 focused ASGI/wire/access-replay tests, 91 frontend
  tests, three actual browser rejoin controls and a browser Stop-event control
  passed. The locked repository ratchet, wire generation, TypeScript compilation,
  Ruff and mypy passed. Public wire shapes match the previous candidate
  (72 TypedDicts and both event unions, including optional fields). The new preparation,
  concurrent-snapshot, missing-status and previous-completion controls
  failed on the earlier candidate (or, for the snapshot, with just its guard
  removed) before passing with the correction.
  A final two-tab timing correction was checked with the actual receipt methods
  in an isolated synthetic harness: both takeover cases failed before and all
  four cases passed afterward. The complete pytest and ratchet checks must run
  again for the final candidate.

- Follow-up review: successful non-history skill dialogue inputs (proposal,
  clarification, intentional cancellation/discard and confirmed save) have
  their own session-local handled acknowledgement. It neither invents a saved
  chat row nor treats validation failure as success. Rejoin receives this
  metadata only with the existing authorized history status; the skill's
  instructions, confirmation and write rules are unchanged. Explicit mode
  inputs also acknowledge an actual state change, not a refused change; their
  existing authorization and mode behavior are unchanged.
- A lost preview-selection send retains the text of that selection alongside
  the draft's attachments. The composer reconstructs generated file notes
  from its attachments on an explicit resend instead of duplicating the notes.
  Send-now uses the same recoverable payload. Withheld history still cannot
  restore the draft or selection.
- Review regressions: the actual scripted ASGI skill dialogue reproduced the
  missing acknowledgements at the old head; both browser/PPTX actual composer
  controls reproduced missing recovery text. Following the fix, 46 focused
  backend/contract/access tests, the full frontend build, all 1,557 frontend
  tests, and the locked ratchet passed. A full local mypy run reported errors
  in unchanged vendored PowerPoint formula/SVG files; the normal full gate
  still must pass on the merge environment.

## Not verified
- Windows: desktop/network reconnect was not exercised on Windows.
- Real model: live provider behavior was not exercised; tests use scripted
  local models and synthetic inputs only.
- Session lifetime is the boundary of request-ID deduplication. This does not
  promise exactly-once effects across a server-process crash/restart.
- The full repository CI and independent merge checks remain required.

## Follow-ups
- [49-11b](https://github.com/OICWS/Coscribe/issues/2102) separately covers an
  interrupted model reply/tool lifecycle. It is not part of this change.
