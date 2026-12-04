# Saved logins, part 4: the offer to save a login after a manual sign-in

Why: decision 0064's last piece. A sign-in form stops the AI and hands the page to the person;
once they have signed in by hand, keeping that login lets the assistant sign in there next time
without asking (issue #1217).

## Shipped
- The Browser panel's content script reports a sign-in the person makes (a real Enter, click or
  submit with one filled password field and a user name before it). It is read in the isolated
  preload, so the page's own scripts don't see it.
- The desktop app passes it on only over https, never while the AI drives the tab, with the host
  taken from the tab's own address (`browserLoginOffer.ts`).
- The panel shows "Save the login for <site>?" unless that user name is already saved for the site.
  Save keeps the password in the keychain as a login and adds it to the conversation's workspace
  (`POST /api/threads/{id}/secret`, audited like the browser prompt's Always allow).

## Not verified
- A real sign-in page on Windows in the packaged app: the real-Electron test (`browser-secret.cjs`)
  signs in on a stub page under xvfb.

## Follow-ups
- A two-step sign-in (user name on one page, password on the next) isn't offered: the user name
  is gone by the time the password is sent.
- A changed password isn't offered as an update; it is changed in Settings › Browser.
- The offer comes when the form is sent, before the site says whether the password was right.
