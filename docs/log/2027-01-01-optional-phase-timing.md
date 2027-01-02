# Optional phase timing for local checks (shipped)

Why: The ordinary Checks step combines several commands, so its total time
does not show which part takes longest.

## Shipped
- Timing is off by default. On Linux, setting `COSCRIBE_CHECK_TIMING=1` for
  `bash scripts/check.sh` adds one numeric pair to stderr per completed
  phase. The first number identifies the phase (1 frontend build, 2 frontend
  tests, 3 static and generated checks including ratchet, 4 pytest). The
  second is elapsed milliseconds from Linux uptime, in 10 ms increments.
- Fast mode omits phase 4. A failed or interrupted phase has no completion
  record. An unavailable clock leaves the checks running without timings.
  No workflow enables timing or uploads results.

## Not verified
- Hosted overhead and Windows behavior. The pytest total includes any
  coverage processing and cannot distinguish worker idle time.
