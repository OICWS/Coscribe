# Verify PowerPoint edits before replacement

An edit can change one label correctly and still rewrite a slide master.
The PowerPoint engine compares the serialized deck against both the original
and the bound edit. It names the changed shape fields and table cells and
reports save timestamps and picture dependencies separately. A change outside
that scope stops publication, including changes to layouts, notes or themes.

The text, shape and table cell tools use the single-file commit from decision
0076. The imported-deck editor and CLI use the same comparison before handing
back bytes. Local MCP returns the engine’s receipt for a new copy and names
unexpected changes when it refuses to create one. See decision 0084 and #1549.

## Not verified

Desktop PowerPoint rendering.
