# A pull request's mutation run picks the nearest tests and stops inside its time limit (shipped)

Why: "Mutation of the changes" died on most pull requests that changed a tool or a settings
route (`tools/_office_search.py`, `web/routes/settings/named_environments.py`, about 10 runs
from 2026-12-02 to 12-05): after 27 to 38 minutes of silence the runner got a shutdown signal
(exit 143) and the job left no result. When no test imported the module itself, the script
fell back to every test that reaches it through the import graph, 57 to 107 files with the web
app's. mutmut runs all of them once, with tracing, in one process before it mutates anything;
reproduced here, that process grew past 4.4 GB in 15 minutes and had not finished.

## Shipped
- `scripts/mutation.py` `_own_tests` walks the import graph outwards from the module and takes
  the first ring that holds a test: the tests that import it, else the tests of the modules
  that import it, and so on. `_office_search.py` now runs 6 test files (was 107), the PDF
  toolkit 10 (was 101), `named_environments.py` 4 (was 57).
- Each changed module's mutmut run stops after `CHANGED_BUDGET_S` (40 minutes, inside the job's
  60): the whole process group is killed, the table's notes say so and a warning annotation
  names the module, instead of the runner dying with no output. It reports; it does not fail.
- Tests in `tests/test_mutation_changes.py` for both. Run here on the PR that failed most recently
  (#1241, `_office_search.py`): 25 mutants in 26 seconds, 17 killed, 8 survived.

## Not verified
- The fixed job on GitHub's runner: the pull request that ships this runs it only on its own
  change to `scripts/mutation.py`, whose changed functions have no mutmut names; the next pull
  request that changes a tool module is the real check.
