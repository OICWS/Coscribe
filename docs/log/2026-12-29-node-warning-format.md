# Keep script diagnostics when filtering Node startup warnings (shipped)

Why: On Windows, Node can name its executable `node.EXE` in a trace hint, leaving startup text in the script error output.

## Shipped
- Filter the trace hint only when it immediately follows a recognized permission startup warning. Preserve unrelated warnings, standalone hints and permission denials. Permission flags are unchanged.
- On Linux with Node 22.24.0, eight of eleven new cases failed before the fix. All eleven passed afterward, along with the other 28 guard tests.

## Not verified
- Native Windows execution. The existing npm registry connectivity check skipped all 12 Node script tool tests locally.

## Follow-ups
- Confirm the Windows results in the normal hosted checks.
