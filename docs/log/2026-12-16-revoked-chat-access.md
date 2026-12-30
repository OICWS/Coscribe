# Verify folder revocation across two chats and restarts (#1264)

## Shipped

Two conversations can initially fetch the same report. After removal both lose access immediately and after a restart. Saving the grant again gives neither chat access. Applying the saved revision in A restores access only there, including after a second restart.

## Checked

Normal tier. The new test passed with the existing #1454 implementation on 7633bf6c. It exercises the real workspace file route, HTTP settings and WebSocket application with a fake model, checking report bytes and 404 responses. Ruff passed.

Fails before: this is a requested integration test of behavior already shipped in #1454. No production change was necessary.

## Not verified

Windows desktop and already running external processes.

## Follow-ups

None.
