# Plugins 2 · one Settings entry

[Issue #2095](https://github.com/OICWS/Coscribe/issues/2095) brings the existing catalog,
skill manager and connector setup into Settings → Plugins. The previous settings targets
open the relevant filter. Existing connector setup, account prompts and site permissions
keep their own routes and storage.

## What to inspect

- Search in the installed list and Discover. Switch between All, Connectors and Skills.
  A package with both a connector and a skill appears in both filtered views.
- Open a mixed package. Overview groups its declared components and presents provenance,
  version and access information. Contents shows files. This follows the supplied Claude
  settings walkthrough while using Coscribe's own controls, colors and localization.
- Check a conflicting skill. The active source has a separate identity from its name.
  Choosing another source changes the active copy. A package switch controls eligible
  skills only. Metadata-only entries do not offer an executable switch.
- Inspect Browser and Computer Use. A switch and a site permission answer different
  questions. The Computer Use setting only makes a separate local rehearsal eligible.
- Check a different pinned version. The UI indicates the difference and explains a
  manual export, removal and reinstall. This branch includes no automatic replacement.

## Local checks

The first settings test failed before the new entry existed. The settings and locale
suite now passes 77 tests. Another 14 feature-index tests pass. Four Playwright flows
exercise connector discovery, skill toggling, language persistence and plugin preview
through installation. The visual run used disposable state, a local model stub and a
six-component archive. It covered both languages and themes, 440 and 500 pixel windows,
an invalid archive, a successful installation, source selection, disabling Browser and
a simulated available version. All 15 captures passed the body overflow check. No account
or connector authorization was used. Changes to account flow selectors still need their
dedicated integration runs before release.

## Concurrent windows

A reviewer reproduced a stale window directing a name-only action to the other copy.
The UI now sends the source identity with file, export, switch and removal operations
for individual skills as well as packages. An inactive skill can be inspected before
selection. A stale switch is rejected and the list refreshed. Preview and Add carry
the reviewed commit. Changing revisions remounts the file viewer so the same path in
two revisions cannot show cached text from the older one.
