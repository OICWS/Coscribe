# A problem report can be saved only if its bytes can be shown (part 1 of #2082)

The browser could silently replace invalid UTF-8 or drop a byte order mark while
keeping the original bytes for download. A successful response could also be
something other than a report.

## Shipped

- The window requires valid UTF-8 and the report's JSON format before enabling
  Save. It keeps the original file for the download. An unreadable response
  offers the existing retry action.
- The crash screen sends the local report route only a known error type or
  `other`, the React error number and locations in `app.js` and on-demand
  `app-<name>.js` scripts under the same origin's `/static/`. The server keeps
  only locations in scripts this build ships. The message stays out of the request.
- The report keeps known check identifiers, states, reason codes or exception
  types, and valid HTTP status numbers from the model check. The checks
  themselves and the optional description are unchanged.

## Not verified

- Windows packaged application and native save dialog.
