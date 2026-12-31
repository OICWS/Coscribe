# The scheduled task tests wait as long as the rest of their file (shipped)

Why: `test_finishing_a_parked_auto_run_keeps_its_tier` ran out of its 10 s in one Windows shard of a
merge candidate (run 52909934615) while it waited for the chat store to save a checkpoint. The other
6,295 tests of the shard passed. #873 raised the same limit from 10 s to 30 s for the runs fired by hand
in this file.

## Shipped
- `tests/test_scheduled_tasks_resume.py`: resuming a parked run after its approval has 30 s, was 10 s.
  In the same test the approval card has 30 s to appear, was about 2 s.
- The wait for a reused chat's title and suggestion has 30 s, was 10 s.
- The limits only stop a hang. Nothing asserts on time.

## Not verified
- That the run was slow and didn't hang is inferred from the traceback. If it runs out of 30 s too, look
  for a hang instead of raising the limit.
