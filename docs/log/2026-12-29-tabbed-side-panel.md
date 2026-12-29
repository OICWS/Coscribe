# One side panel for smaller screens (shipped)

Opening several tools on a laptop can leave too little height for each one.

## Shipped
- Settings → General → Appearance saves Panel layout as `COSCRIBE_PANEL_LAYOUT`.
  Flexible remains the default. Tabbed shows one resizable right column.
- Each conversation keeps its tabs, selection, width and collapsed state in the
  main window. The flexible arrangement stays separate. Switching tabs keeps
  the other tools mounted, including the browser and the side chat draft.
- Background approvals remain signalled. A site request that would be hidden
  with the native browser is shown outside its tab.
- In Tabbed conversations the panel picker also offers Artifacts and Edit
  toolbar. Flexible keeps its More menu. Browser users can open Keyboard
  shortcuts from either menu or press `?` outside a text field.
- The composer responds to the width of the conversation. It reflows a draft,
  moves the attach and send buttons below the text and reduces toolbar labels
  as the panel grows. The dock keeps at least 320px for a visible conversation.
- Files can show two previews at once. The previews stack below 640px of
  available preview space. In panels narrower than 544px the tree sits below
  the open file. Arrow keys switch file tabs.

## Not verified
- The Windows native browser and detached windows on physical displays.

## Follow-ups
- Check the native view across monitor scale changes, including the case
  where an inactive browser asks for site permission.
