# Task details uses the delivered file's own path (Bug 312)

Task details used to fold case in every workspace. On Linux, delivering
`stack/Bill.csv` could select the unsent `Stack/Bill.csv` if activity listed
it first. The Open button and download link then used the draft's bytes.

The result list now compares path names according to the server's workspace
root and keeps the original spelling on the action. Windows drive and UNC
paths retain their case-insensitive matching. A relative action path belongs
to the primary workspace; for a file in another allowed folder, the list
uses the absolute path already supplied by activity rather than its ambiguous
display path. There are no changes to file access or the download endpoint.

Checked on Linux with distinct synthetic CSVs, real SendUserFile results,
Task details in Chromium and byte-for-byte downloads. Windows drive and UNC
semantics were checked with fixture paths, not a native Windows run.
