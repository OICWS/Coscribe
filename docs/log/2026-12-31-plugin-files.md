# Inspect the files in a plugin or skill (partly shipped)

People checking a plugin before installation need to know which copy they are reading. Opening the first skill could skip the package instructions, and a failed folder request could look like an empty folder.

## Shipped

- **Files** identifies the marketplace version or the installed copy, with the available version, date and short commit. Packages open the root README first. Individual skills prefer their own `SKILL.md`.
- The file tree keeps deeper folders closed until selected. The viewer stacks below the tree in a narrow window. Markdown previews omit the metadata header, including on Windows line endings. **Source** keeps the header and colors YAML separately from the Markdown body using the existing CodeMirror parsers. Previews leave remote images unloaded.
- Users can retry an unavailable folder or file, or export the installed folder using the same download as the existing menu. The marketplace continues to use the pinned read routes.

## Screenshots

An isolated local server served a sample package and a standalone skill from disk. The browser loaded the Legal example from the bundled catalog.

| View | Before | After |
| --- | --- | --- |
| English, light | [Package files](screenshots/plugin-files/before-light.png) | [Package files](screenshots/plugin-files/after-light.png) |
| Chinese, dark | [Package files](screenshots/plugin-files/before-dark.png) | [Package files](screenshots/plugin-files/after-dark.png) |
| Chinese, narrow | [Source](screenshots/plugin-files/before-narrow.png) | [Source](screenshots/plugin-files/after-narrow.png) |

[Standalone skill](screenshots/plugin-files/skill.png) · [Marketplace README](screenshots/plugin-files/catalog.png)

## Not verified

- Windows desktop, including the native save dialog.
- External account sign-in. The checks used public files, a stub model and isolated local data.

## Follow-ups

The server provides the listed version and the installed folder. The viewer offers no version history.
