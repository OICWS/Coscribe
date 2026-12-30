# Read a saved workbook range through MCP (shipped)

In the live check for #1275, a client could tell that Sales!B2 had changed
but could not check whether its saved value was 130.

## Shipped

- `coscribe-xlsx` lists worksheets and reads a bounded A1 range. It returns
  formula text separately from the stored result and flags missing or
  unverified caches.
- `coscribe-mcp` exposes `read_sheet` over stdio and authenticated HTTP.
  Both apply the shared folder, file size and expanded package checks.
- The transport tests check Sales!B2, a stale formula cache, a missing cache,
  refusal outside the root and refusal of an oversized range. The wheel test
  checks discovery on both transports.

## Not verified

A live model client and the Windows desktop app.

## Follow-ups

Release decisions remain with #1275.
