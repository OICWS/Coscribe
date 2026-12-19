# Verify a scoped RunNode edit before replacing a document (shipped)

A script can change more of a document than intended. Another writer can also
save a newer version while the script runs.

## Shipped

RunNode uses the same host as RunPython for one existing workspace XLSX, PPTX
or DOCX with typed targets and expected values. Node must support filesystem
permissions and Windows isolation must work. Both limit writes to private
storage. The host compares the result under decision 0084 and publishes only
a verified candidate through SingleFileCommit (0076). Ordinary scripts retain
their existing execution path.

## Not verified

Windows AppContainer and desktop Office were unavailable locally. The Windows
isolation suite includes a live write attempt and a scoped RunNode save.

## Follow-ups

None.
