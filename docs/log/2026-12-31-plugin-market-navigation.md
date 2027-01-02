# Keep plugin browsing and details in one marketplace (partly shipped)

The marketplace used to lose the current list and scroll position when someone opened a connector. Returning from the bottom of the catalog could mean finding the same item all over again.

## Shipped

- Settings keeps one Plugins list. Connectors and Skills filter that list. A mixed package can match both filters. Waiting connections appear in **Needs attention**. Active and inactive items have separate **Included** groups.
- The wide marketplace previews up to four installed items and twelve catalog entries. **Show all** opens a full list with its own search, filters and sort order. Details keep the marketplace width. Back restores the scroll offset and focuses the original item by its identifier.
- The **Add** menu leads to upload, custom connectors, creation, adding a source and managing sources. Removing a source leaves installed items in place. A successful repository check refreshes the cached listing.
- The installed list, connector details and **Verified** filter use the same address check. An installed service sharing a name with another endpoint does not inherit that endpoint’s official label or description.
- The marketplace marks a different connector with the same name as **Name in use**. The listing stays readable and cannot start, sign in to or remove the saved service. This also holds when a package still points to a catalog entry after the connector list refreshes. Local entries must match the command and each argument.
- The changes are in the settings UI. The existing server, tool list, prompts, connection setup and approval rules are unchanged.

## Screenshots

The browser checks used an isolated local server. Installed examples and sign-in states in the comparisons are simulated. The catalog and built-in list come from Coscribe.

| View | Before | After |
| --- | --- | --- |
| Settings, English | [List](screenshots/plugin-market/before-settings.png) | [List](screenshots/plugin-market/after-settings.png) |
| Marketplace, English | [Home](screenshots/plugin-market/before-market.png) | [Home](screenshots/plugin-market/after-market.png) |
| Settings, Chinese, dark | [Row menu](screenshots/plugin-market/before-menu.png) | [Row menu](screenshots/plugin-market/after-menu.png) |
| Marketplace, Chinese, dark | [Details](screenshots/plugin-market/before-detail.png) | [Details](screenshots/plugin-market/after-detail.png) |
| Narrow window, Chinese | [Skills](screenshots/plugin-market/before-narrow.png) | [Skills](screenshots/plugin-market/after-narrow.png) |

[Back to the selected connector](screenshots/plugin-market/after-return.png) · [Add menu](screenshots/plugin-market/after-add.png)

## Not verified

- Windows desktop, live provider sign-in and external plugin downloads. The local checks use Chromium on Linux. The upload test uses a temporary skill on disk.

## Follow-ups

The package file viewer and the permission pages retain their existing controls.
