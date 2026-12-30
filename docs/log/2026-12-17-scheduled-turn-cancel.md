# Keep a cancelled scheduled turn out of completed runs (shipped)

The chat turn handles cancellation so it can show a partial reply. A scheduled
caller could then read an ordinary end of turn and save a false success.

## Shipped

The scheduled prompt adapter detects a new cancellation request during the turn
and passes it back to the run owner. The owner records the existing `stopped`
status and propagates cancellation. Ordinary turns still finish as `completed`.
Graceful server shutdown cancels tracked tasks through the scheduler.

## Not verified

No live server termination. Abrupt process loss has no cancellation callback
and remains subject to restart reconciliation.
