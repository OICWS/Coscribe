# A scan cannot advance an Office revision (#1381)

## Shipped

The workbook and deck checks from #1356 already require an exact output digest. The review
guard still reread every Word path after an execution, even when the script only printed a
number. It now consults the reader's confirmed digest after Read. The existing Python ZIP and
Node copy or buffer witnesses also recognize DOCX files. A separate Word review snapshot
requires a new read when a script changes the file without a shared observation.

## Checked

In both languages, another writer saved before, during or after the workspace scans. The
stale review was refused and the entire file stayed byte-identical until a fresh read.
Before this change four cases accepted the stale review. A real script save followed by
a comment retained the script's paragraph. The original workbook and deck tests still run.

## Not verified

No native Word UI or malicious script was tested. Script evidence is cooperative and grants
no access. The review guard alone cannot exclude external edits after the check.

## Follow-ups

None.
