# A scheduled PDF insertion can recover after a lost reply (partly shipped)

Why: A retry could insert the same page twice, or use a page changed during approval.

## Shipped
- [Decision 0074](../decisions/0074-recovering-an-approved-pdf-insertion.md) covers one approval
  followed by one fixed insertion. A retry checks the saved candidate against the destination.
  If the result is uncertain the run stops and asks the person to inspect the file.
- For a copy, activity records both inputs as read and shows which file the run created.
- Asking again invalidates the previous approval, including on retry from an older checkpoint.
- The scheduled API tests exercise the real PDF engine, including Stop racing the worker.
- Recovery probes with two versions kept the file unchanged for runs from 83a3f331 without
  a revision. In the other direction, retrying on 83a3f331 after replacement inserted the same
  page again. Finish or abandon these runs and keep copies before downgrading.

## Not verified
- Desktop packaging, power loss and Windows file sharing with an open PDF reader.

## Follow-ups
- #1384 and #1381 track the Windows checks and how to extend the contract to other writes.
