# A parked scheduled run's test has 30 s to resume (shipped)

Why: `test_finishing_a_parked_auto_run_keeps_its_tier` ran out of its 10 s in one Windows shard of a
merge candidate (run 52909934615) while it waited for the chat store to save a checkpoint. The other
6,295 tests of the shard passed.

## Shipped
- `tests/test_scheduled_tasks_resume.py`: that wait has 30 s, was 10 s, like the runs fired by hand in the
  same file (#873). It only stops a hang, and nothing asserts on time.

## Not verified
- That the run was slow and didn't hang is inferred from the traceback. If it runs out of 30 s too, look
  for a hang instead of raising the limit.
