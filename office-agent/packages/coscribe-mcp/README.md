# Coscribe MCP Server

Coscribe's office engines as tools for any MCP client (Claude Code, Codex, OpenCode and others).
It runs without the Coscribe desktop app, its web server or an AI provider account.

The server is a thin adapter. Each tool calls the same engine the Coscribe app uses, so the two
return the same result. The engines are
[PDF](https://github.com/OICWS/Coscribe/tree/main/office-agent/packages/coscribe-pdf/),
[PowerPoint](https://github.com/OICWS/Coscribe/tree/main/office-agent/packages/coscribe-pptx/),
[Word](https://github.com/OICWS/Coscribe/tree/main/office-agent/packages/coscribe-docx/),
[Excel](https://github.com/OICWS/Coscribe/tree/main/office-agent/packages/coscribe-xlsx/)
and [Dashboard](https://github.com/OICWS/Coscribe/tree/main/office-agent/packages/coscribe-dashboard/).

## What you get, and what the Coscribe app adds

`read_pdf` returns each page's text with its physical page number, so an agent can quote and
cite a page. It flags pages whose text layer turns Chinese characters into look-alike radicals
(⽬ for 目): such a page looks right, but its copied or searched text won't match. Reading is
done by PDFium, which handles long files quickly.

Use `read_sheet` with `{"path":"budget.xlsx"}` to list worksheets. Add
`"sheet":"Sales","range":"B2:C2"` to check the saved values after an edit.
A range can include up to 1,000 cells. A stored formula result is marked
`unverified` because the reader does not recalculate the workbook.

The Coscribe app adds what a standalone tool can't: searching every PDF in a folder, repairing
those CJK pages when it saves (`EditPdf`), page images, writing and editing PDFs, and a preview
beside the conversation.

## Install and configure

### Install the server

Use Python 3.11.5 or later and [uv](https://docs.astral.sh/uv/). One installation
includes Excel and PDF reading, PowerPoint creation, checking and editing, and Dashboard
validation and offline export, plus local comparison of Excel, PowerPoint and Word edits.

The adapter pins all five engines to its own version. Install 0.2.0 from PyPI and
check the command.

```sh
uv tool install coscribe-mcp==0.2.0
coscribe-mcp --help
```

For a single run, use `uvx coscribe-mcp@0.2.0 --root /path/to/shared-documents`.

To try the release before publication, build and install the six matching
packages from the repository root.

```sh
uv build office-agent/packages/coscribe-pdf --out-dir dist
uv build office-agent/packages/coscribe-pptx --out-dir dist
uv build office-agent/packages/coscribe-dashboard --out-dir dist
uv build office-agent/packages/coscribe-docx --out-dir dist
uv build office-agent/packages/coscribe-xlsx --out-dir dist
uv build office-agent/packages/coscribe-mcp --out-dir dist
uv tool install dist/coscribe_mcp-0.2.0-py3-none-any.whl --find-links dist
```

### Configure the shared folder

The MCP client launches the installed `coscribe-mcp` command. Use its absolute path if the
client's PATH differs from your terminal's.

Set `--root` to a folder containing the documents you intend to share with the agent. The
client and the server process need access to the same local files. The server accepts
ordinary relative paths and checks the resolved directory against the configured folder.
Use regular files with one hard link and ordinary Windows filenames. The listing omits
symbolic links and junctions. Keep the shared tree under the operator's control during use.
Path checks cannot isolate a directory that another process can replace during an operation.

For Claude Code CLI, register it as a local stdio server:

```sh
claude mcp add --transport stdio coscribe -- coscribe-mcp --root /path/to/shared-documents
```

Other clients that support local stdio MCP servers can use the same command and arguments.
For clients using an `mcpServers` configuration, use:

```json
{
  "mcpServers": {
    "coscribe": {
      "command": "coscribe-mcp",
      "args": ["--root", "/path/to/shared-documents"]
    }
  }
}
```

### OpenCode

In OpenCode 1.x, add this to the project's `opencode.json`:

```json
{
  "mcp": {
    "coscribe": {
      "type": "local",
      "command": ["coscribe-mcp", "--root", "C:/Docs"],
      "enabled": true
    }
  }
}
```

For OpenCode V2, place `coscribe` under `mcp.servers` and omit `enabled`. Run
`opencode mcp list` to check the connection, then ask OpenCode to list the shared
folder and read page 2 of a sample PDF through Coscribe. The result should identify
the source page. [OpenCode MCP configuration](https://opencode.ai/docs/mcp-servers/)

### Install optional plugin guides

The server already provides all ten tools. Use local stdio for the writing tools.
Plugins teach a client how to use them and grant no folder access.

In Claude Code, add the marketplace once and run the install command for each
guide you want.

```text
/plugin marketplace add OICWS/Coscribe
/plugin install pptx-pages@coscribe
/plugin install pptx-editing@coscribe
/plugin install dashboard@coscribe
```

In Codex, add the [Coscribe marketplace](https://github.com/OICWS/Coscribe/blob/main/.agents/plugins/marketplace.json)
and select [PPTX Pages](#pptx-pages-plugin), [PPTX Editing](#pptx-editing-plugin)
or [Dashboard](#dashboard-plugin). PDF reading needs only the server.

## Connect over Streamable HTTP

Set `COSCRIBE_MCP_TOKEN` in the server process environment to a randomly generated bearer
token. For example, generate a token with `python -c "import secrets; print(secrets.token_urlsafe(32))"`
and store it in your service's secret configuration. Start the server with:

```sh
coscribe-mcp --root /path/to/shared-documents --transport streamable-http --port 8765
```

Point the client to `http://127.0.0.1:8765/mcp` and configure its
`Authorization: Bearer <token>` header. For a remote client, put the loopback listener
behind an HTTPS reverse proxy. Forward the Authorization header, pass the loopback Host
(e.g. `127.0.0.1:8765`), and disable response caching for this route. Keep the MCP listener
on loopback. The operator provisions the files in the shared directory. Every holder of
the server's token has the same read access to that directory, so use a separate instance
and root for each group that needs a different access boundary.

## Tools

The names are snake_case on purpose and differ from the Coscribe app's own `Read`, `Grep` and
`Glob`: the agent you connect this to has tools of those names for its own files, and these
take paths inside the shared folder (decision 0069).

| Tool | Purpose |
| --- | --- |
| `list_files` | List folders and the files Coscribe can read, one directory at a time. |
| `read_sheet` | List worksheets or read values, formulas and stored results from an XLSX range. |
| `read_pdf` | Extract selectable PDF text with 1-based physical page numbers. |
| `build_deck` (local stdio only) | Compile a pages directory of numbered SVG or HTML slides into an editable .pptx. |
| `check_edit` (local stdio only) | Compare two XLSX, PPTX, DOCX or PDF files against the declared edit without writing. |
| `check_deck` | Check an existing .pptx relative to the shared folder without modifying it. |
| `inspect_deck` (local stdio only) | List a presentation's revision, slide IDs, shape IDs and permitted edits. |
| `edit_deck` (local stdio only) | Apply inspected edits to a new .pptx copy without replacing any file. |
| `check_dashboard` | Check a Dashboard source page and its datasets without writing a file. |
| `build_dashboard` (local stdio only) | Check a Dashboard and export it as one offline HTML file. |

### Reading edit receipts

When `inspect_deck` offers `replace_picture`, provide a raster in the shared folder.
For example, `{"action":"replace_picture","slide_id":256,"shape_id":4,"image":"photo.jpg"}`
retains the frame and crop. Use `picture` to add a new picture. Replacement can
leave the old image embedded and is unsuitable for redaction.

For an inspected shape offering `bounds`, use the returned slide and shape IDs.
For example, `{"action":"bounds","slide_id":256,"shape_id":2,"bounds_emu":{"left":0,"width":2743200}}`
sets the left edge and width while preserving top and height. Supply only the
requested fields in absolute integer EMUs (914400 per inch), before rotation.

When `inspect_deck` lists `cell` on a table, send an operation such as
`{"action":"cell","slide_id":256,"shape_id":3,"row":0,"col":1,"value":"125"}`.
Use the inspected IDs and zero-based coordinates. Text is literal. A hidden
merge member or a duplicate cell refuses the whole copy.

Use `check_edit` to compare an original with a copy made by any editor. Use `edit_deck`
to make a new PowerPoint copy from operations you specify. Both return a `receipt`
over local stdio only.

| What to check | `check_edit` (XLSX, PPTX, DOCX, PDF) | `edit_deck` (PPTX) |
| --- | --- | --- |
| Which files? | The version 1 receipt identifies the inputs by `before_sha256` and `after_sha256`. | The result's `path` and `revision` identify the new copy alongside the receipt. |
| What changed? | `requested` lists changed targets. `unchanged` lists declared targets that stayed the same. | `requested` lists changes from the supplied operations. The writer checks the saved values against its plan before creating the copy. |
| Which side effects did the engine allow? | `allowed` | `allowed_consequences` |
| What else changed? | `collateral` lists unexpected changes even when other checks are inconclusive. | A collateral change or missing planned edit stops the save with an error. A successful receipt has `collateral: []`. |
| What remains uncertain? | `unverified` lists gaps and reasons to investigate. | The receipt has no `unverified` or `unchanged` field. |

For `check_edit`, choose targets from the original file. An empty `scope` asks
whether all fields the engine compares were preserved. Fields the engine does
not model are not compared, so a clean receipt does not prove the files are identical.

For a PDF, use `{"page": 2, "field": "content"}` for marks such as a footer,
`{"page": 2, "field": "annotations"}` for annotations and links, `{"field_name": "customer"}`
for a form field, `{"outline": 1}` for the first bookmark or `{"property_name": "/Title"}`
for a document property. Page and outline numbers start at one. If `unverified`
contains `page order`, check the order separately, even when both pages are in
`requested` and `collateral` is empty.

Suppose the title on slide 2 of `board.pptx` should change from March to April.
If `inspect_deck` returns slide ID 257 and title shape ID 3, check the copy
with these arguments.

```json
{
  "before": "board.pptx",
  "after": "board-april.pptx",
  "scope": [{"slide_id": 257, "shape_id": 3, "field": "text"}]
}
```

Both receipts can list `text slide 2 shape 3` under `requested` even if the agent
chose May. **A change at a requested target does not prove the edit is right.**
Read the saved title and check that it says April.

**An `unverified` finding is not a pass**, even when `collateral` is empty. For
example, after a change to `Sales!B2`, `recalculated Sales!C2: unchecked_cache`
means the stored formula result in C2 still needs checking. Recalculate it and
compare the result with the expected value.

### Dashboard plugin

Copy [sales.html and sales.dashboard](https://github.com/OICWS/Coscribe/tree/main/office-agent/packages/coscribe-dashboard/tests/sample/) into the
shared folder. Ask the agent to check `sales.html`, report the order count, then export
`report.html` over local stdio. The result contains both orders and the total of 42,
including the underlying data needed offline. Use a new output name for each export.
Keep the source files for edits. The Coscribe app adds a live Dashboard panel where you
can see each figure's sources as you work.

### PPTX Pages plugin

Install the tools above and configure a local stdio server with a dedicated writable project
folder. Building updates the deck and the pages folder's build.json. Share only folders the
client should be able to change. A shared HTTP token grants no build access.
A local build and a Slides panel edit cannot publish the same pages folder concurrently.
On a deck conflict, reopen the current deck and pages before deciding whether to retry.

The Coscribe app adds the Slides panel, slide-by-slide editing and history.

### PPTX Editing plugin

Connect the local stdio server to a dedicated folder with
an existing PPTX. The folder must support hard links for safe creation of new copies.

For example, ask an outside agent to “Open board.pptx, change the editable title
on slide 2 from March to April, and save board-april.pptx. Check the copy and leave
the original alone.” The guide uses the IDs and revision from `inspect_deck` for
`edit_deck`. Reinspect the source if it changes. Both tools are local only.

PDF reads are bounded in size, and image-only pages have empty text. The HTTP
transport uses an administrator token and a fixed server-side root. OAuth, per-user
workspaces, file upload, and writing over HTTP are separate capabilities.

## Try it

For PowerPoint, use local stdio and put numbered slide sources such as
`slides/01.svg` and `slides/02.svg` in the shared folder. Ask the client
to build `review.pptx` from `slides`, then check the resulting file and
report any slide warnings. To check a presentation alone, share the PPTX
without the source folder.

Put a PDF with selectable text in the configured folder and ask your agent to use Coscribe
to summarize the opening pages with page references. The `read_pdf` result contains text
keyed by physical page number, counting from 1. Scans without a text layer yield empty
text. The tool schema describes page selection and the truncation indicator.

<!-- mcp-name: io.github.OICWS/coscribe-mcp -->
