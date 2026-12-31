# Synchronize the quiet-command test with the idle check (shipped)

Why: `test_a_long_quiet_command_is_not_taken_for_a_stall` could measure the
fake server's delayed worker startup instead of a running command's silence.
A local 1.25-second artificial pre-worker delay reproduced that distinction.

## Shipped
- The fake emits command-start before acknowledging the turn and waits for a
  test-owned release signal after the real idle check has observed 1.5 seconds
  of command silence. The completion result and text assertions remain, as do
  the 0.5-second idle threshold and 20-second outer limit. The silent-turn
  negative control and runtime implementation are unchanged.
- Linux locked environment: baseline two controls passed; under the artificial
  delay the original positive failed and negative passed. Both revised controls
  passed with and without the delay; seven ordinary fake lifecycle controls
  passed. The artificial delay is not part of the patch.

## Not verified
- Windows-hosted CI; the precise cause of the earlier hosted failure is not
  established by a synthetic delay.
