---
name: pptx-editing
description: Inspect an existing PPTX and change supported shape positions, sizes, text, table cells or fill, remove a shape or insert or replace a picture in a new PowerPoint copy with Coscribe MCP.
---

Use the local Coscribe MCP server over stdio. Read the live descriptions of
`inspect_deck` and `edit_deck`. If unavailable, ask the user to connect that server
to the intended project folder. This guide grants no access itself.

1. Find the requested file in the shared folder with `list_files`. Inspect the original.
   Match the user's description to a slide and object by content, then use their IDs.
   If several objects match, ask which to change. Check the deck reason, allowed
   actions and any refusals before preparing a batch.
2. Keep the revision from that inspection. Request only the supported changes in
   `edit_deck`. Choose a fresh output name in the shared folder. For an insertion
   or replacement, use a raster image already shared there. To keep the frame
   and crop, use `replace_picture` only when offered for that shape. Supply its
   ID and the new `image` path. Old image data can remain embedded, so this
   cannot guarantee redaction. For a table that allows `cell`, pass its slide
   and shape IDs, zero-based `row` and `col`, and literal text in `value`. Confirm the
   address first. Only the upper-left cell of a merge can be edited. Name each cell
   once in a batch. For a shape offering `bounds`, read `bounds_emu` and set only
   the requested left, top, width or height in that object. Use absolute integer
   EMUs (914400 per inch) and positive dimensions. Check the changed axes in
   the receipt. Preserve the source and all unrelated objects.
3. If the file changed, inspect it again and confirm that the same target still
   matches before retrying. If an operation is unsupported, explain the refusal.
   Do not flatten or rebuild the slides to work around it.
4. Inspect the new copy and confirm the requested content. Run `check_deck` on
   that file. Report its path, what changed, and any remaining warnings.
