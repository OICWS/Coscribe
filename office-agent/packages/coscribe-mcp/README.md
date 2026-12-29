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

Use [DOCX Editing](#docx-editing-plugin) in a checkout build to change a
specific phrase in a Word paragraph or table cell, fill a form or update a check box. Use
[XLSX Editing](#xlsx-editing-plugin) to update Excel inputs and check derived
formula results and chart values. Both leave the original in place.

The Coscribe app adds what a standalone tool can't: searching every PDF in a folder, repairing
those CJK pages when it saves (`EditPdf`), page images, writing and editing PDFs, and a preview
beside the conversation.

## Install and configure

### Install the server

Use Python 3.11.5 or later and [uv](https://docs.astral.sh/uv/). One installation
includes Excel and PDF reading, PowerPoint creation, checking and editing, and Dashboard
validation and offline export, plus local comparison of Excel, PowerPoint, Word and PDF edits.

The adapter pins all five engines to its own version. Install 0.2.1 from PyPI and
check the command.

```sh
uv tool install coscribe-mcp==0.2.1
coscribe-mcp --help
```

For a single run, use `uvx coscribe-mcp@0.2.1 --root /path/to/shared-documents`.

The server is also listed in the official
[MCP Registry](https://registry.modelcontextprotocol.io/v0.1/servers?search=coscribe) as
`io.github.OICWS/coscribe-mcp`.

For unreleased tools, including DOCX and XLSX Editing, build the six packages from
the same checkout. Start in the repository root with an empty `dist` directory.
Use `--reinstall` to replace older engines that have the same version number.
Otherwise the adapter can fail to start when it imports a new function.

```sh
for p in coscribe-pdf coscribe-pptx coscribe-dashboard coscribe-docx coscribe-xlsx coscribe-mcp; do
  uv build office-agent/packages/$p --out-dir dist
done
uv tool install --reinstall dist/coscribe_mcp-*-py3-none-any.whl --find-links dist
```

Maintainers publish new versions with the `MCP release` workflow; the steps are in
[RELEASING.md](RELEASING.md).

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

The server provides the tools. Use local stdio for the writing tools.
Plugins teach a client how to use them and grant no folder access.

In Claude Code, add the marketplace once and run the install command for each
guide you want.

```text
/plugin marketplace add OICWS/Coscribe
/plugin install pptx-pages@coscribe
/plugin install pptx-editing@coscribe
/plugin install docx-editing@coscribe
/plugin install xlsx-editing@coscribe
/plugin install dashboard@coscribe
```

In Codex, add the [Coscribe marketplace](https://github.com/OICWS/Coscribe/blob/main/.agents/plugins/marketplace.json)
and select [PPTX Pages](#pptx-pages-plugin), [PPTX Editing](#pptx-editing-plugin),
[DOCX Editing](#docx-editing-plugin), [XLSX Editing](#xlsx-editing-plugin)
or [Dashboard](#dashboard-plugin).
PDF reading needs only the server.

To test an unreleased guide locally, add the checkout as the marketplace in
each client. Use `claude plugin marketplace add /path/to/Coscribe` or
`codex plugin marketplace add /path/to/Coscribe`, then install the chosen
guide, for example `codex plugin add xlsx-editing@coscribe`.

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
| `inspect_docx` (local stdio only, checkout) | Read a .docx revision and exact paragraph text with body and table locations. |
| `edit_docx` (local stdio only, checkout) | Replace inspected text in a new .docx copy and verify the saved paragraphs. |
| `inspect_docx_form` (local stdio only, checkout) | Read a .docx revision and locate body form fields, check boxes and locks. |
| `fill_docx_form` (local stdio only, checkout) | Fill inspected Word form fields in a new .docx copy and verify the stored answers. |
| `inspect_xlsx` (local stdio only, checkout) | Read a .xlsx revision and locate typed input values and formats. |
| `edit_xlsx` (local stdio only, checkout) | Replace existing input values in a new .xlsx copy and verify dependent caches. |
| `check_deck` | Check an existing .pptx relative to the shared folder without modifying it. |
| `inspect_deck` (local stdio only) | List a presentation's revision, slide IDs, shape IDs and permitted edits. |
| `edit_deck` (local stdio only) | Apply inspected edits to a new .pptx copy without replacing any file. |
| `check_dashboard` | Check a Dashboard source page and its datasets without writing a file. |
| `build_dashboard` (local stdio only) | Check a Dashboard and export it as one offline HTML file. |

### Reading edit receipts

Use `check_edit` to compare an original with a copy made by any editor. Use
`edit_deck`, `edit_docx`, `fill_docx_form` or `edit_xlsx` to make a new copy from operations you
specify. These tools return a `receipt` over local stdio only.

| What to check | `check_edit` (XLSX, PPTX, DOCX, PDF) | `edit_deck`, `edit_docx`, `fill_docx_form`, `edit_xlsx` |
| --- | --- | --- |
| Which files? | The version 1 receipt identifies the inputs by `before_sha256` and `after_sha256`. | The result's `path` and `revision` identify the new copy alongside the receipt. |
| What changed? | `requested` lists changed targets. `unchanged` lists declared targets that stayed the same. | `requested` lists changes from the supplied operations. The writer checks the saved values against its plan before creating the copy. |
| Which side effects did the engine allow? | `allowed` | `allowed_consequences` |
| What else changed? | `collateral` lists unexpected changes even when other checks are inconclusive. | A collateral change or missing planned edit stops the save with an error. A successful receipt has `collateral: []`. |
| What remains uncertain? | `unverified` lists gaps and reasons to investigate. | The receipt has no `unverified` or `unchanged` field. |

For `check_edit`, choose targets from the original file. An empty `scope` asks
whether everything was preserved. Everything in the files is compared except save dates
and a program's own bookkeeping, so a clean receipt does not prove the files are identical.
Bookkeeping means values every save writes again, such as revision IDs, page and word
counts and calculation chains. This holds from 0.2.1: 0.2.0 compares a list of known fields,
so its clean receipt can miss a change.

A PowerPoint `text` or `cell` target covers the text together with its size, color and other
formatting. If only the words should change, look at the formatting yourself.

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

### DOCX Editing plugin

Connect the checkout build over local stdio. Share a folder that supports
hard links for creating new files. The host model can receive the returned
paragraphs. Share only documents the client should see.

For example, ask “In report.docx, change April to May in the first table’s
Delivery cell. Keep April in the heading. Save report-may.docx and check it.”
Use the location from `inspect_docx` to distinguish the two paragraphs.
Pass the exact full original text, the new text, the paragraph number and
the same inspection's revision to `edit_docx`. The result binds the
source digest (`source_revision`) and the copy digest (`revision`).
Inspect the copy at that revision and check both locations.

For `check_edit` an original paragraph ID or text anchor must be unique.
The paragraph number in `edit_docx` can distinguish two identical texts
when the location is clear. A changed file needs fresh inspection. A locked
or unsupported target, an invalid Word body or an existing output stops
the write. Keep the refusal and the original file intact.

For a form, inspect the fields with `inspect_docx_form`. If the Contact
check box is off at f1, the following operation turns it on.

```json
{"place": "f1", "name": "Contact", "old_value": false, "new_value": true}
```

Give `fill_docx_form` a fresh output name, the inspected revision and one
operation per field. A protected file or a blocked field stops the batch.
Report the field's name and the refusal. Inspect the saved fields and
check the receipt, which names the answers that changed. A paragraph
comparison alone cannot verify hidden form state.

### XLSX Editing plugin

Connect the checkout build over local stdio to a project folder that
supports hard links. Share only workbooks the host model may read.

For example, inspect `budget.xlsx` with `inspect_xlsx` on the Sales sheet,
range `A1:C3`. If B2 is the East region's Units input, holds the number 10
and has no refusal reason, use the inspected revision with `edit_xlsx` and
the following operation.

```json
{"sheet": "Sales", "cell": "B2", "old_value": 10, "new_value": 11}
```

Choose a fresh output such as `budget-east.xlsx`. Inspect that copy and
match its `revision`, B2 and the other inputs to the request. For a separate
`check_edit` comparison, use `{"sheet":"Sales","cell":"B2","field":"value"}`
in `scope`. Compare both SHA-256 digests with `source_revision` and `revision`
from the edit. A comparison cannot certify saved formula results. Report
its uncertainties separately from the writer's cache checks.

The [Excel engine](https://github.com/OICWS/Coscribe/tree/main/office-agent/packages/coscribe-xlsx/)
allows only existing inputs. It refuses an unsupported formula, an ambiguous
chart cache, protection or any unplanned change. If a workbook changes,
inspect it again before requesting a new copy.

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
