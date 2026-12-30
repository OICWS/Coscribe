# Stage script inputs outside writable TEMP (shipped)

All contained runs have write and delete access to the same scratch tree.
That allowed a second run to change code already prepared for launch.

## Shipped

The server writes Python and Node sources, the wrapper, its configuration and
the Office output probes to a separate runtime folder granted read access.
TEMP, caches and output receipts stay in scratch. The same server-generated
name pairs the folders. The final process owner cleans up both, including on
handover to the background watcher.

## Not verified

The AppContainer write-denial test needs Windows CI. The common read grant
does not hide source text from other contained scripts. Off Windows the folder
guard remains a best-effort check.
