# PowerPoint and Excel refuse edits based on an older read (shipped)

Two conversations can work in the same folder. A file lock serializes their saves, but the
second conversation may still be editing a version the first one has replaced.

## Shipped

- The coordinator shares the text tools' revision dictionary with the PowerPoint and Excel
  tools and both script runners. Each conversation keeps its own SHA-256 digests.
- The tools record reads and saves under the file lock. An edit based on a changed file
  asks the conversation to read it again. A first write still needs no prior read.
- RunPython and RunNode refresh the revisions of decks and workbooks in `files_written`.

## Not verified

- Opening the resulting files in desktop PowerPoint and Excel on Windows.

## Follow-ups

- Word and MCP write tools remain in #1264.
