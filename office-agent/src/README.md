# Coscribe MCP Server

Coscribe provides a standalone MCP server for reading office files. It runs without the
Coscribe desktop app, web server, or an AI provider account.

## Install and configure

From a checkout, install the standalone package into an isolated tool environment:

```sh
uv tool install ./office-agent/src
```

You can also build a wheel with `uv build ./office-agent/src` and install that wheel with
`uv tool install /path/to/coscribe_mcp-0.1.0-py3-none-any.whl`. The MCP client launches
the installed `coscribe-mcp` command. Use its absolute path if the client's PATH differs
from your terminal's.

Set `--root` to a folder containing the documents you intend to share with the agent. The
client and the server process need access to the same local files. The server accepts
relative paths and rejects paths that resolve outside the configured folder.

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

| Tool | Result |
| --- | --- |
| `list_files` | Supported files and folders, one directory at a time |
| `read_pdf` | Selectable text with physical page numbers |
| `read_docx` | Paragraphs and tables in document order |
| `read_xlsx` | A window of worksheet cells with cached values and worksheet names |
| `read_pptx` | Shape and table text with slide numbers |
| `read_text` | A window of UTF-8 lines from Markdown, CSV or plain text |

Readers have bounded file and result sizes. Office files provide their extractable
content, and image-only pages have empty text. The HTTP transport uses an administrator
token and a fixed server-side root. OAuth, per-user workspaces, file upload, and writing
documents are separate capabilities.

## Try it

Put a PDF with selectable text in the configured folder and ask your agent to use Coscribe
to summarize the opening pages with page references. The `read_pdf` result contains text
keyed by physical page number, counting from 1. Scans without a text layer yield empty
text. The tool schema describes page selection and the truncation indicator.

<!-- mcp-name: io.github.oicws/coscribe-mcp -->
