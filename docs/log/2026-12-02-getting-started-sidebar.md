# Getting started sits at the foot of the sidebar (shipped)

Why: the checklist from the first-run work was a pill fixed to the window's bottom left; it
belongs with the conversations, under their list, like the reference the maintainer showed.

## Shipped
- `GettingStarted` (`frontend/src/components/onboarding/`) is mounted by `NavRail.tsx` under the
  conversation list instead of by `main.tsx`. Collapsed, it is a row ("Getting started 1/4")
  that expands in place; the down arrow collapses it again; Hide in its "..." menu removes it,
  remembered in the browser (`coscribe-getting-started-hidden`).

## Not verified
- The Windows desktop app; checked in Chromium on Linux (light and dark, sidebar pinned open).

## Follow-ups
- The sidebar starts collapsed, so a new user sees the checklist only once they open it.
