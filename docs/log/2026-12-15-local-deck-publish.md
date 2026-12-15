# Keep local deck builds and panel edits from publishing together (#1261)

## Shipped

The engine and the panel take the same nonblocking OS claim on the pages folder before reading the build record and hold it through publication. Contention reaches stdio as an explicit tool conflict and the app as DeckChangedError (409). The claim survives replacement of either file and releases on process exit. No distribution, new transport or HTTP write access.

## Checked

Both injected overlaps failed on f2c5cfa9. A second-process MCP build now loses at the panel publication boundary, and the panel loses during MCP compilation. Each winner reopened with matching package and page hashes. 22 tests passed across both races, adapter scope, HTTP and panel recovery. One Windows case skipped. Backend fast checks passed. One-slide medians over three warm operations (panel / MCP) were 55.43 / 28.03 ms on main and 34.08 / 20.48 ms here in isolation. Under simultaneous pytest and static checks this branch measured 92.32 / 64.62 ms, so these small samples do not establish a speedup.

## Not verified

Windows delete-on-close behavior, network shares, power loss between standalone engine replacements and non-participating writers.

## Follow-ups

None.
