# Saved logins, part 2: the desktop app types a login only on its own site (partly shipped)

Why: part 1 (#1218) has the server send `type_secret` with a login's password and hosts; the
desktop app has to type it without letting it reach another site or the model
([decision 0064](../decisions/0064-a-saved-login-is-typed-into-its-own-site.md), issue #1217).

## Shipped
- `type_secret` (`office-agent-desktop/src/main/browserAgentSecret.ts`): the field must be a
  one-line input (text, email, tel or password) in a frame that is https on one of the login's
  hosts, checked before the click and again right before the text goes in, with the field focused.
  The value goes in as typed input; the field is checked only for being non-empty, never read.
  Results and errors name the secret, never the value.
- `scripts/browser-secret.cjs` runs it in a real Electron tab against pages served on https and
  http: typed on the login's host, refused on another host, over http and into a textarea. It runs
  in the Windows desktop smoke job.

## Not verified
- The click that focuses the field in the test is the page's `focus()`: the protocol's mouse
  events need a painted window, which the headless run here didn't have. The Windows job runs it
  the same way; the real click path is the one `browser_type` already uses.

## Follow-ups
- Offer to save a login after a manual sign-in, and Settings › Browser (part 3).
