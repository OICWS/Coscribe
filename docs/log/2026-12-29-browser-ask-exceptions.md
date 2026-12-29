# Keep “Ask each time” for a subdomain (shipped)

Saving a workspace could discard a subdomain's “Ask each time” choice. The browser
would then follow the parent's “Use without asking” or “Not in the browser” rule
(bug 431 in #2065).

## Shipped

- Edit workspace → Sites shows the inherited rule until the user chooses one for
  the subdomain. Saving the workspace or changing one site keeps an explicit
  “Ask each time” that overrides the parent.
- While a chat waits to adopt a parent's allowance, the subdomain still needs
  its own consent. The workspace's site limits continue to apply.
- Earlier saves left no record of discarded choices. To restore one, add the
  subdomain if missing, choose “Ask each time” and save the workspace.

## Not verified

- Windows packaged app checks for #2024 include reopening the workspace after a
  restart and verifying the prompt with both parent rules.

## Follow-ups

None beyond the Windows checks in #2024.
