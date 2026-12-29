# Select a supported Node runtime for CI (shipped)

Why: the locked frontend dependencies no longer support Node 20. The Vitest
failure reporter can itself fail on that runtime, obscuring the original test
failure.

## Shipped
- The nine test workflows use `^22.13.0`, the supported Node 22 release line
  with a minimum minor version that meets the frontend and desktop lockfiles.
  Test commands, selection, time limits and all merge gates are unchanged.
  The release workflow is unchanged. The frontend README states the local
  development requirement.
- On Node 22.24.0/npm 10.9.9, the clean locked frontend install emitted no
  engine warnings. The unchanged local fast check passed all 1,567 frontend
  tests across 214 files, matching the base's test inventory, and all static
  checks. A disposable deliberately failing Vitest test printed its assertion
  and complete failure counts, returned exit code 1, and was removed before
  the normal check.
- The local verification used Python 3.12.16 and uv 0.13.15 for the locked
  Python install. A parsed YAML comparison confirmed that only the ten Node
  selectors changed. Documentation impact checks passed.

## Not verified
- The local checks are not hosted Windows, browser or merge-candidate runs;
  the normal hosted checks are still required. No release or installer was
  made.

## Follow-ups
- Diagnose the existing frontend import timeouts separately. These checks do
  not establish a speed improvement or prove that the unsupported Node
  version caused the timeouts.
