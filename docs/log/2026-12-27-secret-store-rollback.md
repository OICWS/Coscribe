# Keep saved credentials usable when an update fails (shipped)

An unsuccessful update in Settings > Secrets could leave a saved login unusable.

## Shipped

- Coscribe stores the replacement in a separate keychain entry and reads it
  back to verify it before switching the saved login to that entry.
- If saving fails, Coscribe reports the error. It keeps the previous credential
  when the login still uses it. If Coscribe cannot confirm which entry is in
  use, it keeps both.

## Not verified

- Windows Credential Manager was not tested on a Windows machine.

## Follow-ups

- Provider and connector credentials remain separate work under
  [#1341](https://github.com/OICWS/Coscribe/issues/1341).
