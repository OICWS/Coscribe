# One side panel for smaller screens (shipped)

Opening several tools on a laptop can leave too little height for each one.

## Shipped
- Settings → General → Appearance saves Panel layout as `COSCRIBE_PANEL_LAYOUT`.
  Flexible remains the default. Tabbed shows one resizable right column.
- Each conversation keeps its tabs, selection, width and collapsed state in the
  main window. The flexible arrangement stays separate. Switching tabs keeps
  the other tools mounted, including the browser and the side chat draft.
- Tabbed hides duplicate tool buttons while open. Side chat marks unread
  replies. Approval alerts leave the active tool alone. The amber count
  opens the oldest request. The tab itself restores the previous view.
- Background tasks separates pending reviews from running and finished
  work. Task details shows the current step and collapses empty sections.
  Manual choices take priority without changing Flexible preferences.
- Narrow browser toolbars group secondary actions. The web browser fits
  the page to the Tabbed panel once a drag settles. Flexible keeps the
  desktop viewport. Native site requests remain visible outside a hidden tab.
- In Tabbed conversations the panel picker also offers Artifacts and Edit
  toolbar. Flexible keeps its More menu. Browser users can open Keyboard
  shortcuts from either menu or press `?` outside a text field.
- The composer responds to the width of the conversation. It reflows a draft,
  moves the attach and send buttons below the text and reduces toolbar labels
  as the panel grows. The dock keeps at least 320px for a visible conversation.
- Files can show two previews at once. The previews stack below 640px of
  available preview space. In panels narrower than 544px the tree sits below
  the open file. Arrow keys switch file tabs.
- Right-click or Shift+F10 opens a menu on tool, file and desktop browser
  tabs. Close commands stay within the row. Reordering keeps the selected
  tab and both file previews. Web pages can open in the system browser.

## Not verified
- The Windows native browser and detached windows on physical displays.

## Follow-ups
- Check the native view across monitor scale changes, including the case
  where an inactive browser asks for site permission.
