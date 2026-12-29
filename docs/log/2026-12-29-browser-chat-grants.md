# Revoke browser access for one site in one chat (shipped)

Temporary access used to last until quit. A grant for a parent domain could also skip a
workspace's prompt for a separately listed subdomain (#2139).

## Shipped

- Settings → Browser lists each temporary grant with its chat and a Revoke button. The
  section disappears when the last grant is gone. The next step in an open chat checks
  permission again.
- A more specific Ask needs its own grant. A grant for that same site still works.
  Workspaces keeps the saved rules. Saving a workspace allowance creates no chat grant.
- The page identifies device, workspace and chat settings, with one link to Workspaces.
  Clearing browsing data leaves temporary permissions in place.

## Not verified

- Windows checks for #2024 include quitting and restarting, switching workspaces,
  revoking access during a chat and following a redirect to another site.

## Follow-ups

None beyond the Windows checks in #2024.
