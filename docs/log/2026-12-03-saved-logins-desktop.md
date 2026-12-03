# Saved logins, part 2: the desktop app types a login only on its own site (partly shipped)

Why: part 1 (#1218) has the server send `type_secret` with a login's password and hosts; the
desktop app has to type it without letting it reach another site or the model
([decision 0064](../decisions/0064-a-saved-login-is-typed-into-its-own-site.md), issue #1217).

## Shipped
- `type_secret` (`office-agent-desktop/src/main/browserAgentSecret.ts`): the field must be a
  one-line input (text, email, tel or password) in a frame that is https on one of the login's
  hosts. A check without the value runs first; then one synchronous script in that frame checks
  again and writes the value with the input's value setter, firing `input` and `change`, so no
  navigation or focus change can come between the check and the write (protocol key input goes to
  whatever has focus, so it isn't used). The field is checked only for being non-empty, never
  read. Results and errors name the secret, never the value; the server's redaction of every tool
  result also covers a page that copies it into its title, URL or a dialog.
- `scripts/browser-secret.cjs` runs it in a real Electron tab against pages served on https and
  http: typed on the login's host, refused on another host, over http and into a textarea. It runs
  in the Windows desktop smoke job.

## Not verified
- A site whose sign-in form reacts only to key events, not to `input`, would not see the
  password; no such site was tried.

## Follow-ups
- Offer to save a login after a manual sign-in, and Settings › Browser (part 3).
