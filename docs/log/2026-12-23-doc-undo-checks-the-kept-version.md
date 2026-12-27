# Doc Undo puts back only the version it names

Second part of batch 45, row R5 in #1341.

- **Bug 194:** Undo put back whatever a kept copy held, even when its bytes were not the version
  asked for, and reported another version. It now refuses, as for a version no longer kept, and the
  Doc and its history stay as they are. A damaged copy of the version that is open is written again.
- The kept copies and their list are replaced whole through the shared retry. The list is written
  before old copies are removed: before, a stop between the two left a list that named a missing
  copy, and the Doc's history could not be used again.
