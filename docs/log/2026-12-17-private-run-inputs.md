# Read only the current run's script inputs (shipped)

Moving scripts out of writable scratch kept them intact but every contained
run still held the read capability for the entire input tree.

## Shipped

Foreground and background launches derive the input folder from the server's
run name. Windows grants read access on that folder alone. Failure stops the
launch. The grant goes away with the folder and a normal sweep can retire the
old parent grant. The scratch and conversation folder rights stay the same.

## Not verified

Real AppContainer access checks run on Windows CI. Off Windows, the folder
guard remains a best-effort check.
