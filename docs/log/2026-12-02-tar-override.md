# The desktop build tools use tar 8, without the extraction and PAX bugs (shipped)

Why: 17 Dependabot alerts on `tar` in `office-agent-desktop/package-lock.json` (16 high, 1
moderate; symlink escapes out of the extraction directory, PAX header injection, a memory and CPU
blow-up, hangs). The lock had 7.5.22; the fixes are in 8.0.0 to 8.0.2, and Dependabot could not
move it because `app-builder-lib` and `node-gyp` (under `@electron/rebuild`) ask for `^7.5.x`,
including their latest releases. Only the build tools use tar, on archives they download
themselves, so it was not exploitable in the shipped app.

## Shipped
- `office-agent-desktop/package.json` overrides `tar` to `^8.0.5`; one copy, 8.0.5, is
  installed. `npm audit` reports 0 vulnerabilities. electron-builder's `app-builder-lib` calls
  `create` and `extract` with a `file`, which 8.x keeps.
- node-gyp 12 also streams a download into `tar.extract()`, which 8.x no longer returns as a
  stream, so `build.npmRebuild` is off: electron-builder no longer runs `@electron/rebuild`, the
  only way node-gyp is reached. The app has no native modules (its one dependency is `dotenv`),
  so that step had nothing to rebuild.
- tar 8 requires Node 22, so the CI jobs that install the desktop packages (`desktop` in
  office-agent CI, `desktop smoke`, `desktop build (Windows)`) move from Node 20 to 22.
- Checked on Linux with Node 22: `npm run typecheck`, `npm run build`, and
  `electron-builder --linux tar.gz`, which extracts the downloaded 7-Zip tarball and writes the
  app archive through tar 8.

## Not verified
- A Windows installer build: `desktop build (Windows)` is manual-only. A local
  `update-desktop.sh` build needs Node 22 or later on that machine.

## Follow-ups
- Drop the override, and turn `npmRebuild` back on, once electron-builder and node-gyp depend on
  tar 8.0.2 or later; a native module needs the same first.
