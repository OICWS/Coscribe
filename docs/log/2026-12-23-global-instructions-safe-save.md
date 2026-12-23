# Keep Global instructions intact while Settings loads or saves (shipped)

Why: Opening the editor before its first read finished could save the empty placeholder in place of existing instructions.

## Shipped
- A successful read enables Edit. A failed read offers Retry without opening an empty editor.
- Typing and Done share one ordered saver. Closing an untouched editor does not write; deliberately clearing loaded text still saves. A slow save cannot replace a newer draft in the editor. Reopening Settings waits for previously confirmed writes before it loads the instructions.
- Component tests hold the actual memory read and write requests and check the exact contents sent, including restoring the original text while a replacement is pending and closing and reopening before its response.

## Not verified
- Native Windows UI, real personal instructions, and simultaneous edits from separate windows.
