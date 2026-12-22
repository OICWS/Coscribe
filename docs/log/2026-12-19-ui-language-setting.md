# Save the app language in Settings (partly shipped)

The desktop client needs to keep its language when it starts on a different port.

## Shipped
- The settings route stores `COSCRIBE_UI_LANGUAGE` in `.env` and returns it through
  `/api/config`. Only `en` and `zh-CN` are accepted. Neither requires a server restart.

## Not verified
- The Windows desktop language switch and relaunch depend on the client changes.

## Follow-ups
- The Settings control (#1705) and native menus and dialogs (#1706) are tracked in #1701.
