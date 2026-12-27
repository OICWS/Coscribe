# A script opens what the edit tools write in the real Office (shipped)

Why: row V3 of batch 47. Microsoft's schema check in CI says whether a file follows the format, not
whether Word, Excel or PowerPoint opens it without a repair.

## Shipped
- `scripts/office_open_check.py`: `make` writes about 60 results of the edit tools, `open` opens
  each on Windows and records errors, repairs, the page count and one exported page. One file of
  each kind is broken on purpose, so a run in which Office does not refuse or repair them fails.
- A file that is missing or changed since `make` stops the run, a kept result counts only for the
  same file, and a page counts only when this run exported it.
- `docs/manual-checks.md` says when to run it.

## Seen
On 2026-12-24 all 60 files opened without a repair in Office 16.0 (build 20625) and exported a page.
Excel accepted the first broken sample, a cell outside its row, without a word; the sample now has
merged areas that overlap, which Excel refuses.

## Not verified
Other versions of Office, a fault that Excel tolerates in silence, and editing on after opening.
The run was made with the first version of the script, before these checks of its own results. The
new version has not run with real Office. The new broken Excel sample: only that kind of damage was tried, in another file.
