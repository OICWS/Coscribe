"""Coscribe's office engines as MCP tools: a thin adapter, with no reading logic of its own.

Each engine gets one module here that maps its functions to tools (`pdf.py` for `coscribe_pdf`);
`server.py` adds the shared folder scope and the transports."""
