# Text, copies, downloads and templates are saved whole or not at all (shipped)

Why: the writer inventory in #1381 found five writers that opened the live file for writing. A
full disk or a crash half way through left the original cut short. CopyFile could also replace a
version somebody else had saved since the conversation read the file.

## Shipped
- Write, Edit and MultiEdit stage every text file, as they already did for Docs, dashboards and
  HTML, and check the bytes they read again just before replacing it.
- CopyFile and DownloadImage do the same. CopyFile refuses if either file changes during the copy,
  or if the destination changed since this conversation read it. Both report the SHA-256 they saved.
- SaveTable, SavePageAsPdf, browser downloads and chat uploads claim a free name when they
  publish, so a file created meanwhile is kept and no partial file stays behind.
- ExtractTemplate saves the deck and its description together, or keeps the earlier template.

Cost against main (Linux, median of nine): saving a 10 KB text file 0.11 to 0.36 ms, 1 MB 1.1 to
2.6 ms, 20 MB 46 to 75 ms. Copying over a 20 MB file 10 to 88 ms, for hashing both files and the
staged copy.

## Not verified
- A disk that is really full, and a file held open by another Windows program. The tests inject
  the failure.

## Follow-ups
- An existing .xlsm is saved without a field comparison, a revision check or a receipt (#1381).
- BuildPresentation reports no receipt when it replaces an earlier build (#1381).
