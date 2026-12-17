# Run the isolation tests on the latest stable Windows Python (shipped)

The regular Windows suite uses Python 3.11. A change to temporary-directory
permissions in a later interpreter previously went undetected.

## Shipped

The separate Windows Python compatibility workflow selects the newest stable
CPython available through setup-python. It runs both isolation and script guard
suites on relevant PRs, nightly and on manual dispatch. The required Windows
job and the product dependency lock are unchanged.

The first run exposed Windows Python 3.15 failures. In the contained Python
wrapper, temporary directories under the run's TEMP now inherit its scratch
grant on 3.13 and later. The isolated stderr probe excludes editable site
packages and applies the same startup warning filter as the script tool.

## Not verified

Only those suites run in this environment. It leaves out IronCalc and
Zstandard, whose locked releases lack Windows wheels for CPython 3.15.
