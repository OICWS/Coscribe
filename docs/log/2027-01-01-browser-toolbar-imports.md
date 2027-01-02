# Keep the Browser toolbar independent of the full dock (shipped)

Importing the Browser widgets also loaded the dock's panel windows and
Settings. The toolbar needed only the panel's visibility and bounds key.

## Shipped

- Both the web and desktop panels now pass those values to the toolbar.
  The compact menu closes when the panel hides, moves or resizes.
- An import test guards against loading the full Dock or Settings entry.
  Both panel tests cover moving a visible panel and switching languages
  with the menu open. The English and Chinese guides name the shared
  selection action and explain where to find it on a narrow panel.
- In local Chromium, importing `browser/index.ts` alone loaded 12 TypeScript
  modules, down from 529. The count under `components/settings/` fell from
  98 to zero. The full panel and the app still import Settings.

## Not verified

- Windows packaged app startup time and overall CI duration.

## Follow-ups

- None.
