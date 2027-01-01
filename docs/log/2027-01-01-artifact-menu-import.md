# Load artifact menus without the Slides editor (shipped)

Why: Four Artifacts components imported the Slides entry just to display a
menu. That also loaded the presentation editor, which itself uses Artifacts.

## Shipped
- Moved SlideMenu alongside the Artifacts file menu. Slides still exports
  SlideMenu and MenuEntry for existing callers, including Doc.
- Added a regression test that rejects loading the Slides entry when opening
  the Artifacts module. It failed before the move and passed afterward.
- The local fast check passed all 1,717 frontend tests. Independent review
  confirmed the menu logic and translations were preserved.
- A local Chromium fixture used synthetic inputs to check both menu exports,
  keyboard shortcuts, Escape, disabled items, submenu selection, edge placement
  and the Doc font menu in English and Simplified Chinese.

## Not verified
- Windows, native Office, full application workflows and the full Python suite.
- The isolated import experiment did not establish an overall CI speedup or
  show that all import timeouts share a cause.

## Follow-ups
- Continue tracking import reliability under recurring maintenance #2064.
