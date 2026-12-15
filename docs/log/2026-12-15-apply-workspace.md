# Applying a saved workspace to one chat (#1436)

## Shipped

Saving changes the definition for new chats. Existing chats keep their applied settings in the same private store. The main folder belongs to the chat until adoption. A removed extra folder, secret, site or execution permission is restricted immediately. A later expansion needs adoption. Names are shared metadata.

The picker shows the effective folder and the pending revision. Applying checks the previewed revision between turns and persists only after rebuilding tools. A folder switch appears in chat. Running work retains its starting root.

## Checked

Reopened two chats and verified writes in different folders, missing-folder failure and retry, saving while busy and revocation. 41 backend tests, 60 reducer tests and seven Chromium cases passed. The two secret cases used the same temporary keyring as CI. Checked the build and Python fast checks.

## Not verified

Live providers, native desktop and a long-running external process. Already started OS operations cannot be recalled.

## Follow-ups

None.
