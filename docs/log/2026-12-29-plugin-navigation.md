# Keep plugin menus and connector links in context (shipped)

The [Plugins acceptance check](https://github.com/OICWS/Coscribe/issues/2095#issuecomment-8171921978)
found that Escape closed Settings from a menu and two labels pointed people to the wrong place.

## Shipped

- Escape closes the open skill, plugin or connector options menu or the marketplace Add menu
  and returns focus to its button. A second Escape can close Settings.
- The connector page names the plugin it returns to. Direct visits keep the list or
  marketplace as their return destination. Returning preserves the search.
- A hooks-only plugin says Coscribe cannot run its components. Connector declarations
  still explain separate setup and authorization.
- [Chromium screenshots](screenshots/2095-navigation/) cover English and Simplified Chinese,
  light and dark themes, and a 480 px window. The examples use two local packages.

## Not verified

- Windows desktop focus behavior. The Plugins keyboard test can run there.
- External account sign-in. No service was connected.

## Follow-ups

None for these three findings.
