# Keep plugin menus inside narrow Settings windows (shipped)

At 320 pixels the navigation rail left less room for a connector menu than its preferred width. The first frame could clip the left edge when the user chose reduced motion. The menu could also make Settings scroll sideways.

## Shipped

- Fit the menu to the available panel width before choosing whether to open above or below the button. Let long labels wrap.
- Measure the panel again when its width changes. Keep keyboard focus in the menu and return it to the button on Escape.

## Screenshots

Chromium with reduced motion and a local test connector. The resize test went from 320 to 760 pixels and back. Before the fix the panel overflowed by four pixels at all three sizes. The test now checks the panel and menu for zero overflow, then checks End and Escape.

| Window | Before | After |
| --- | --- | --- |
| Open at 320 pixels | [Menu](screenshots/plugin-menu/before-small-en-dark-320-menu.png) | [Fitted menu](screenshots/plugin-menu/review-entry-en-dark-320-connector-menu.png) |
| Return to 320 pixels | [Focused action](screenshots/plugin-menu/before-small-en-dark-320-resize.png) | [Focused action](screenshots/plugin-menu/review-entry-en-dark-320-resized.png) |

## Not verified

- The packaged Windows desktop application and operating system display scaling.

## Follow-ups

None.
