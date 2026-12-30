# Download the current workspace file (shipped)

Chromium could reuse an earlier download after a file was replaced or removed
at the same path (#1609, bug 31).

## Shipped

- Original downloads use a new URL key to bypass entries cached before upgrade.
  The thread file route sends no-store for unversioned downloads, including
  missing files. Versioned image previews keep their URLs and cache policy.
- Chromium tests check PowerPoint with current fonts, the Files download link
  for Excel, and an upgrade with a previously cached response.

## Not verified

- Windows desktop downloads and live model calls.

## Follow-ups

- None for this bug.
