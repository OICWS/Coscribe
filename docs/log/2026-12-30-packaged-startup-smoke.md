# Keep the packaged startup smoke test running (shipped)

Why: the Windows Desktop Build run 52736000381 built both packages but the startup
test stopped before its packaged version assertions: Electron's main-process
evaluation had no dynamic import callback.

## Shipped
- Read the same running app version and packaged manifest channel using Node's
  synchronous built-in module loader in the serialized Electron callback.
- Test that callback in a Node evaluation context without an import callback;
  confirm the previously failing path can read the manifest and still rejects
  a mismatched channel. Keep the existing startup scenarios and assertions,
  Windows package tests and upload gates unchanged.

## Not verified
- Windows: run both packaged startup smoke tests on the actual portable and NSIS
  installations through the normal Desktop Build workflow.
