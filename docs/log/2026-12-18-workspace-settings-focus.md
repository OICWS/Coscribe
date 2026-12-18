# Workspace settings keeps keyboard focus (#1609, bug 17)

The workspace dialog takes focus during loading and moves it into the editor when ready. The background stays inert. The picker provides a stable return target because the gear disappears with its menu. The editor has a neutral tab stop before Close so that Enter after two reverse tabs from Name does not invoke Update or pin navigation.

In Chromium on b0e3005b, the Default workspace gear, Name, Shift+Tab twice and Enter pinned navigation. After the fix the same keys stay in the editor. Escape returns to the picker and Enter opens its menu again. Dirty backdrop clicks keep edits and Cancel discards them. Windows desktop and screen reader behavior were not checked.
