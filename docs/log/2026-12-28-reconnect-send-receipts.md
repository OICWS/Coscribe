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
