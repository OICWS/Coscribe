# CoScribe MCP Server

CoScribe exposes PDF text extraction as a local stdio MCP tool. The standalone package
runs without the CoScribe desktop app, web server, or an AI provider account.

## Install and configure

From a checkout, install the standalone package into an isolated tool environment:

```sh
uv tool install ./office-agent/src
```

You can also build a wheel with `uv build ./office-agent/src` and install that wheel with
`uv tool install /path/to/coscribe_mcp-0.1.0-py3-none-any.whl`. The MCP client launches
the installed `coscribe-mcp` command. Use its absolute path if the client's PATH differs
from your terminal's.

Set `--root` to a folder containing the PDFs you intend to share with the agent. The
client and the server process need access to the same local files. The server accepts
relative paths and rejects paths that resolve outside the configured folder.

For Claude Code CLI, register it as a local stdio server:

```sh
claude mcp add --transport stdio coscribe -- coscribe-mcp --root /path/to/pdfs
```

Other clients that support local stdio MCP servers can use the same command and arguments.
For clients using an `mcpServers` configuration, use:

```json
{
  "mcpServers": {
    "coscribe": {
      "command": "coscribe-mcp",
      "args": ["--root", "/path/to/pdfs"]
    }
  }
}
```

## Try it

Put a PDF with selectable text in the configured folder and ask your agent to use CoScribe
to summarize the opening pages with page references. The `read_pdf` result contains text
keyed by physical page number, counting from 1. Scans without a text layer yield empty
text. The tool schema describes page selection and the truncation indicator.
