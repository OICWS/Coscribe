# Share long groups of Windows tests across pytest workers (shipped)

Why: the [first split run](https://github.com/OICWS/Coscribe/actions/runs/50087568371)
spent 18m38s and 9m48s in Tests. The two runners had similar sums of JUnit times, but
36 adjacent revision checks on the first runner accounted for 964 seconds. A single
worker could receive all 36 together.

## Shipped
- `.github/workflows/windows.yml` uses `--maxschedchunk=1` on the shard that includes
  `tests/test_office_revision_checks.py`. Other shards keep xdist's default batching so
  tests can share module-scoped script environments. The two runners still divide files
  by nightly timings, use four workers each, and report through the same required `pytest` job.

## Not verified
- A replay of the measured case times omits worker startup, queueing and contention.
  The Windows PR run measures the actual difference between shards.

## Follow-ups
- Record the measured split in the PR for #1587.
