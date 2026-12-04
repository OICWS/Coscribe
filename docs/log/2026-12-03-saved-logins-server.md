# Saved logins, part 1: the server types a login's password through the desktop app (partly shipped)

Why: signing in is the step the AI can't do in the built-in browser; every sign-in form stops it
and hands the page to the person. Collins asked for a password manager that keeps passwords in the
machine's own store ([decision 0064](../decisions/0064-a-saved-login-is-typed-into-its-own-site.md),
issue #1217).

## Shipped
- A secret may carry a user name, which makes it a login: `SecretStore.save(..., username=)`,
  `PUT /api/secrets/{name}` takes `username`, `list_secrets` shows it. The password stays in the
  keychain like any secret value.
- `browser_type` takes `{{secret:NAME}}` as its whole text: the server checks the conversation was
  given the secret and sends the desktop app the action `type_secret` with the value and the
  login's hosts. Every other browser tool refuses a placeholder. `SecretAccess` is the check
  `http_request` and the browser now share.
- The sign-in hint and the secrets instructions tell the model to use a saved login when there is
  one.

## Not verified
- Typing a login on a real page: the desktop app doesn't know `type_secret` yet, so a call fails
  with "Unknown browser action" until part 2.

## Follow-ups
- Part 2 (desktop): type only where the field's frame is https on one of the hosts, never read a
  password field back, offer to save after a manual sign-in.
- Part 3 (frontend): Settings › Browser with the saved logins and clearing browsing data.
