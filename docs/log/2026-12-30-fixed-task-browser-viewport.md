# Keep a task's browser layout stable during replay (shipped)

A report button could move into a menu when someone narrowed the panel or reduced
the window height. A minimum width alone could not keep the recorded layout.

## Shipped

- The task editor offers five preset page sizes. It also keeps any other saved
  or suggested size in the list so editing a task won't round its dimensions.
  New browser tasks default to 1280 × 768 without a suggestion.
  Older workflows keep their 1280-pixel minimum and variable height until enabled.
- The scheduler copies the chosen size into each run. Electron clips the visible
  page to the panel and keeps the layout and picture coordinates independent of
  panel size. A person taking over can reach the whole page. The tab restores
  the site zoom and releases the lock even when the panel is hidden.
- When several tasks start in the same minute, the command stream reads each
  run's size on a separate pool. It can still reach the desktop when every
  workflow worker is waiting for a browser reply.
- A later manual zoom change still applies to the site. Ordinary chat
  follows the panel dimensions again after a run or a workflow test ends.
- The command line shows the proposed dimensions when confirming a task
  and saves them on creation or an explicit change.
- TestWorkflow uses the saved size or the new draft’s suggestion through the final
  screenshot. Agent steps and their delegates use the same dimensions as direct
  browser steps. The layout is released before chat continues. Site permissions
  stay the same.
- A mismatched layout stops the step and reports both dimensions before a click.
  For example, at 125% display scale Chromium rendered 1365 × 769 as 1366 × 770.
  The latter size replayed exactly in the same test.

## Not verified

- Windows with real mixed-DPI monitors and the native taskbar (#2024).
- Live model choices and external accounts. Tests used local responsive pages.

## Follow-ups

- Repeat the native browser checks on Windows under #2024.
