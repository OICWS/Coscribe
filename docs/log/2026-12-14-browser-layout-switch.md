# The AI's browser lays a page out at desktop width only where it is needed (shipped)

Why: since #886 every page the AI used, in any chat, was laid out at least 1280 px wide while
the turn lasted. In the panel beside the chat (often about 560 px) the person saw only the left
part, with no way to reach the rest, on sites that lay out fine at the panel's width. The fixed
width was meant for saved workflows on sites such as SAP's WebGUI, which clip toolbars or fold
menus when narrow (#1401).

## Shipped
- A chat keeps the panel's width. A click target beyond the panel's edge still widens the page as
  far as it needs (`TabCdp.widenTo`, as #884 did), until the turn ends.
- A saved workflow's run keeps the 1280 px floor (`saved_workflow` on each step).
- A site can be switched to the desktop layout, remembered with the browser's settings
  (`desktopLayoutSites`, `desktopLayoutFor` in `browserPermissions.ts`): by the person, with
  "AI works on <site> at desktop width" in the panel's ⋯ menu, which applies at once to pages
  the AI is using; or by the AI, with `OpenPage`'s `desktop_layout` (true or false). A workflow
  made with that argument replays it in its runs.

![Before: a chat, page cut at the panel's edge](screenshots/browser-layout-1-chat-before.png)
![After: the same chat, page at the panel's width](screenshots/browser-layout-2-chat-after.png)
![The site switched to desktop width](screenshots/browser-layout-3-site-on-desktop-width.png)
![The switch in the panel's menu](screenshots/browser-layout-4-menu-switch-on.png)

Checked in Electron under Xvfb (`scripts/browser-native.cjs`, real CDP, panel 710 px): a chat
page is 710 wide and fails on `main` (1280); a button 1050 px in, inside a box that clips, is
still clicked; a run gets 1280; `OpenPage` with `desktop_layout: true` gives 1280 in that and
later turns; the person's switch changes the width at once both ways. Screenshots from a harness
that loads the built panel module with a local page.

## Not verified
- On Windows, and on a real SAP WebGUI page.
- A workflow made in a narrow chat on a site whose menus fold, then run at 1280: the run's
  healing has to re-find a folded-menu step.

## Follow-ups
- Let the person see the right part of a page wider than the panel (`docs/plan.md`).
