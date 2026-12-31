# Every file counts in a folder's fingerprint with its lengths (shipped)

Why: accepting a folder's `.coscribe/` is a yes to the files in it as they are (decision 0109).

## Shipped
- Every file counts by its kind, name and content, each with its length, and the whole SHA-256 is kept.
- A folder accepted in an earlier version asks once more. Its accepted `deny` and `ask` rules hold
  meanwhile, also when its record is from before those rules were kept with it.

## Not verified
- none

## Follow-ups
- none
