# Verify a scoped RunPython edit before replacing a document (shipped)

A workspace scan can mistake another editor's save for a script output. Restoring a
backup after the script exits could overwrite the newer document.

## Shipped

RunPython can edit one existing workspace XLSX, PPTX or DOCX with typed targets
and expected values. The host binds a pre-image, checks the live file is protected
and grants Windows AppContainer access to private work and TEMP. The script stays
in the foreground and offline. The host closes the process tree before checking
the candidate.

The Excel, PowerPoint and Word engines compare modeled fields under decision 0084.
Only a verified candidate goes through SingleFileCommit (0076). A journal lets
an identical retry confirm an interrupted replacement without rerunning the script.
Only confirmed files count as output. Ordinary scripts keep their existing grants.

## Not verified

Windows AppContainer and desktop Office were unavailable locally. The Windows
isolation suite includes a direct write attempt from a child process.

## Follow-ups

RunNode is the next adapter under #1381.
