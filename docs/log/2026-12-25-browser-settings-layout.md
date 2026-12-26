# Browser settings group login information and browsing data (shipped)

Why: Make the saved-login settings easier to scan and use without changing how browser credentials or permissions work.

## Shipped
- Grouped saved logins, their security and permission explanation, the existing workspace link, and their add/edit form in one card; grouped clearing browsing data in another.
- Added a concise heading, useful empty state, and matching English and Simplified Chinese descriptions. The full-width site field sits above side-by-side user name and password fields on wide settings panels, stacking at narrower widths. Save and Cancel stay together at the right.
- Kept the existing host validation, write-only password behavior, credential edits and deletion, workspace permissions, and browsing-data clearing. Added focused regression tests and checked the full settings entry in Chromium in both themes and languages, using only synthetic credentials.

## Not verified
- Windows desktop rendering, real operating-system keychain access, and real Electron cookie/site-data clearing; the local browser tests exercised the actual settings frontend and secret API with disposable state, a fake keychain, and a synthetic desktop clear bridge.

## Follow-ups
- None.
