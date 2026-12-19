# Identify incomplete mutation reports and split script mutants (shipped)

Why: [The scripts job on #1676](https://github.com/OICWS/Coscribe/actions/runs/50449521799/job/155666492206) hit its 40-minute budget after reporting progress on 201 of 346 mutants. The other modules had finished, and the combined table omitted the missing result.

## Shipped

- The changed-module summary compares the planned matrix with the uploaded jobs. It reports incomplete work for missing or duplicate results, inconsistent manifests or timeouts. Surviving mutants remain advisory.
- Only `tools/exec/scripts.py` uses four jobs. They enumerate the original changed functions with the pinned mutmut generator, sort the fully qualified IDs and take every fourth one. The five-module selection cap applies before splitting.
- Each job records its selected files, test IDs from the initial pytest run, full mutant list and individual outcomes. The original coverage checks and branch protection are unchanged.

## Not verified

- Timing under other runner loads. The comparison on the PR covers two fixed work trees.

## Follow-ups

- Watch queue times and total runner usage on future edits to the script runner.
