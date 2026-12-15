# A reopened conversation keeps its model after a restart (shipped)

Why: the maintainer reopened conversations and always found the default model in the picker,
whatever the conversation had used. A conversation's model lived only in its in-memory session,
and the desktop app starts a new server each launch, so every reopened conversation came back on
`settings.default_model` (#1416).

## Shipped
- `conversation/thread_meta.py`: `ThreadModelStore` keeps a conversation's last model and effort
  level in `<thread>.model.json` under the state directory, and `opening_model` picks the model a
  session opens on.
- `ChatSessionLG.switch_model` saves the choice after every successful switch (the picker, a
  scheduled run's model, the default taken by a conversation opened before any provider).
- A session opens on its saved model and effort when the model is still turned on in Settings and
  resolves; otherwise, and for a conversation with no saved choice, on the default as before.
  A new conversation always starts on the default.
- Deleting a conversation deletes its saved choice (`ThreadMetaStore.delete`).
- No notice when a saved model is unavailable and the conversation opens on the default; the
  picker already shows the default (the maintainer's decision on #1420).

## Not verified
- The desktop app on Windows: quit and reopen it, then reopen a conversation that had switched
  model. Covered by a test that starts the server twice on the same state directory.

## Follow-ups
- A /fork still starts on the default model, not the source conversation's.
- The CLI checks a saved model against the session's own model only, so it opens on the default.
