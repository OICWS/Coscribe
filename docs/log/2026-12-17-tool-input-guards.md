# Bound input processing and keep tool output within its assigned folders

## Shipped

- The Word comment writer parses both package parts with explicit XML settings and rejects document types before rewriting the archive.
- Title cleanup examines at most 4,096 characters and stops token matching at tag boundaries.
- Design asset reads and copies validate their locations. Copies publish atomically. Dashboard pages give a file label and a short explanation for data errors.
- Regression tests also cover home expansion under a read grant and conversation task storage.

## Not verified

- Windows filesystem behavior and the individual CodeQL traces require separate checks.

## Follow-ups

- Track scanner dispositions under #1438.
