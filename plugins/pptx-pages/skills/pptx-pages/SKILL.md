---
name: pptx-pages
description: Build an editable PowerPoint presentation from SVG pages or check an existing deck with Coscribe MCP.
---

Use the local Coscribe MCP server. Read the live tool descriptions (docstrings) of
`build_deck` and `check_deck` for their arguments and results. If they are unavailable,
ask the user to configure coscribe-mcp over stdio for the intended project folder.
The plugin itself grants no file access.

## Compose a deck

1. Read the source material. Keep numbers, units, dates and names faithful to it.
   Plan one claim per slide and decide what evidence the audience should see.
2. Use the host's file tools in the shared project. Make a separate folder for the source
   pages. Give each page a number such as 01-cover.svg or 02-results.svg. Keep local
   pictures under assets/ inside that folder. Preserve the pages and build.json for edits.
3. Use a consistent canvas, palette and type scale. Leave margins around titles and
   allow for line wrapping. Prefer native text, rectangles, paths and circles over a
   screenshot. Start a page like this and replace the example copy with the user's material.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
  <rect width="1280" height="720" fill="#ffffff"/>
  <text x="72" y="106" font-size="42" fill="#15304b">Quarterly results</text>
</svg>
```

4. Build once with `build_deck`. Read the page diagnostics, repair the affected sources,
   then rebuild and use `check_deck` on the saved presentation. For a check alone,
   skip the build. If the file changed elsewhere, choose a new output and keep the original.

The Coscribe app adds the Slides panel, slide-by-slide editing and history.
