# Saved logins, part 3: Settings › Browser (partly shipped)

Why: a saved login ([decision 0064](../decisions/0064-a-saved-login-is-typed-into-its-own-site.md),
issue #1217) needs a place where the person adds, changes and deletes it; Collins asked for a
browser section of its own in Settings rather than a row under Capabilities.

## Shipped
- Settings › Browser lists the saved logins (site, user name, name) with Add, Change and Delete;
  a new login is named `LOGIN_<HOST>`. The password field is write-only.
- A "Browsing data" row clears the browser panel's cookies and site data (desktop app only), which
  signs the panel out of every site.
- Settings › Secrets lists only the secrets without a user name and points to Settings › Browser.

## Not verified
- Clearing browsing data on Windows in the packaged app: the IPC handler is new and only the
  renderer side was tried, with a stub.

## Follow-ups
- Part 4 (desktop): offer to save a login after the person signs in by hand in the panel.
