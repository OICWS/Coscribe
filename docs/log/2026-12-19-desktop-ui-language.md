# Native menus and dialogs follow the app language (partly shipped)

Why: The desktop menus stay in view alongside Settings. A startup error can appear before
the page has loaded.

## Shipped
- Read the app language from the sidecar's settings file, defaulting to English.
- Switch application and tray menus immediately through the main window's preload.
  Browser menu items, screenshot and data-clearing dialogs, and the startup error box
  read the current language as they open.
- Exercise both languages in the shell regression and the Electron smoke test.

## Not verified
- Windows appearance and the Settings control with this shell.

## Follow-ups
- #1705 adds the renderer control. #1701 tracks screenshot acceptance and rollout.
