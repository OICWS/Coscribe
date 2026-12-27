# Keep the launch token out of the server log (shipped)

Why: found while checking the packaged Windows app. `coscribe-server.log` held `/ws/…?token=…`
for every chat connection, and people share that log when they ask for help. The token is new at
each launch and works only on the same computer, unless `COSCRIBE_LAUNCH_TOKEN` fixes one.

## Shipped
- uvicorn writes a WebSocket's whole address to its error logger even with the access log off. A
  filter on that logger (`web/local_guard.py`) writes `token=[hidden]` instead, for accepted and
  refused connections.

## Not verified
- The packaged Windows app. The test runs the same server start with real connections.
- Logs written before this change keep their old tokens, which stopped working when the app closed.
