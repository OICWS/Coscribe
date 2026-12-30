# Share slow Windows revision checks across both runners (shipped)

Why: the [first split run](https://github.com/OICWS/Coscribe/actions/runs/50087568371)
spent 18m38s and 9m48s in Tests. The two runners had similar sums of JUnit times, but
36 adjacent revision checks on the first runner accounted for 964 seconds. A single
worker could receive all 36 together.

## Shipped
- `scripts/windows_shards.py` balances the revision checks by each case's nightly JUnit
  time. The remaining files keep the existing nightly file balancing. Both runners start
  with their own revision cases, keeping the default xdist batching and four workers.
- New revision cases go to the second runner. Without timings, the existing file split
  still applies. The required `pytest` job stays unchanged.

## Not verified
- Local collection and timing replay cannot measure Windows contention. Compare both
  Tests steps in the hosted PR run under #1587.
