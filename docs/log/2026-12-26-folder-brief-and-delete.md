# Two conversations share one folder brief (shipped)

Two conversations could ask the side model about the same folder before either
saved the answer. A refused folder deletion also left the next step unclear.

## Shipped
- Conversations on the same event loop using the same state file and folder path
  share a pending brief. Each still shows only its own folders. Cancelling one
  request leaves the other running. A later “Read again” makes a fresh request.
- When given a folder, `DeleteFile` explains that it sends one file to the
  Recycle Bin. It tells the model to leave the contents alone, avoid scripts and
  commands, and let the user remove the folder in File Explorer.

## Not verified
- Windows and a live model. A local fake model received one request from two
  overlapping conversations through the activity endpoint.

## Follow-ups
- None.
