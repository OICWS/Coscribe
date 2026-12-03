# 0064: A saved login is a secret that the browser types into its own site

Status: proposed (2026-12-03, issue #1217; Collins asked for a password manager in the project
thread). Narrows [0003](0003-secrets-promise.md): a value may now reach a web page, not only a
request.

## Context
Signing in is the step the AI can't do in the built-in browser: a sign-in form stops it and hands
the page to the person, every time. Electron has no password manager of its own. Secrets (0003)
already keep a value in the OS keychain, bound to hosts, out of the model's sight; but they reach
only `http_request`.

## Decision
- **A login is a secret with a user name.** The name, the user name and the hosts are in
  `secrets.json` and the model sees them through `list_secrets`; the password is in the keychain
  like any secret value, at least 8 characters, so it can be blanked from what comes back.
- **The AI types it with `browser_type`**, writing `{{secret:NAME}}` as the whole text. The server
  checks that the conversation was given the secret, as for `http_request`, and that it is a login, and sends the value and
  the hosts to the desktop app, not in any reply. The app types it only into an input of the
  element's own frame when that frame is https on one of the hosts, and never reads such a field's
  value back. Other text tools (`browser_fill_form`, `browser_steps`, `browser_evaluate`) refuse a
  placeholder.
- **Saving:** after the person signs in by hand in the panel, the app offers to keep that site's
  login; a saved one is given to the conversation's environment. Settings › Browser lists the
  logins (add, change, delete) and clears the browser's data; a workspace's sites stay in
  Settings › Workspaces (0050).

## Consequences
The promise stays 0003's: the model cannot see a value. A page that holds the field can read it, as
it can read anything typed there, which is why only the secret's own hosts get it, over https. A
step whose page moved to another site between the snapshot and the typing fails rather than types.
A secret without a user name is never typed into a page: it was saved for requests only. Text
redaction can't blank a picture, so a page that shows the password (a "show password" toggle) can
show it in `browser_screenshot`.
