# The Windows main window remembers its size and position (partly shipped)

Why: The fixed 1280 × 860 window left much of a large display unused and could
extend past the taskbar on a smaller display.

## Shipped
- Center the first Windows window on the display under the pointer, using 80%
  of the work area width and 85% of its height in device-independent pixels.
  Lower the minimum size on small displays to fit that initial window.
- Save the normal bounds and maximized state under Electron's user data folder.
  Reopen on the display with the most overlap, or recenter on the active display
  if the previous one is gone. Showing a live tray window keeps its current size.
- Exercise synthetic displays, invalid profiles and tray behavior in the desktop
  tests. The Windows smoke test uses one isolated profile across three launches
  to check maximized and normal restoration.

## Not verified
- Native Windows startup and restoration, including physical mixed-DPI displays.
  The local English and Chinese layout checks used Chromium on Linux.

## Follow-ups
- Check the Windows desktop smoke result for #1341 AA.
