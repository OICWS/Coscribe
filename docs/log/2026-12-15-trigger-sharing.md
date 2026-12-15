# Reading scheduled runs during an update

## Shipped

List and single reads still share the run lock with replacement. A short Windows
sharing denial retries the file operation alone. Persistent failures reach the caller.
Parsing runs once. Saving stages the serialized task once and removes the temporary
file if replacement fails.

## Checked

On Linux with the Windows retry policy selected in the fixture, six denial cases failed
on 50ab0ba6. A transient denial now takes two calls and a persistent denial five.
The uncontended path has one call and no delay. Windows waits at most 200 ms in
total across four retries per denied operation. The tests compare the old bytes and
receipt after failure, poll during updates and check a scheduled copy for one insertion
with the original PDF unchanged.

## Not verified

The local run does not exercise a Windows file handle. The PR's Windows pytest run
covers the same tests at the pushed revision.

## Follow-ups

None.
