# 0069: Office engines are packages the app and its plugins share; MCP is an adapter

Status: proposed 2026-12-07 (#1261, #1273; the maintainer chose this shape in the project
thread). Adds to 0058, which it does not change.

## Context
The maintainer's direction (2026-11-25, `docs/plan.md` item 6) ships Coscribe's strongest office
capabilities as standalone plugins that share one engine with the app so the two never drift.
The first standalone server (#1273) put a fresh Word, Excel and PowerPoint reader next to the
app's own, and made the app import its PDF reader from the MCP package: two readers per format,
and an app that depends on a transport.

## Decision
- **An engine is a package of its own** in `office-agent/packages/<name>/`, with its own
  `pyproject.toml`, tests and README. It imports neither `coscribe` nor a transport (MCP, HTTP,
  LangChain); `lint-imports` checks both.
- **The app uses the engine from this checkout** as a uv workspace member and a dependency, and
  keeps no second copy: a change to how a format is read or built is made in the engine.
- **Adapters are thin.** `coscribe-mcp` maps each engine's functions to MCP tools, one module per
  engine, and adds only the shared-folder scope and the transports. A plugin using an engine
  (0058) is a skill plus that server. The app never imports an adapter.
- **Copied upstream scripts are an exception.** A skill such as `plugins/pdf` may ship the
  original scripts with their license and source revision, without an MCP server. Keep the
  upstream copy intact in the first commit. Each correction needs a failing test and a
  modification notice. Coscribe's own Office engines remain shared packages.
- **Engines come one at a time** in the order of `docs/plan.md` item 6. PDF reading went first
  because it was small and already written; PPTX Pages is next.
- An engine and its adapter are versioned together; the adapter pins the engine version.
- **An adapter's tools keep their own names.** `coscribe-mcp` names its tools in snake_case after
  what they do (`list_files`, `read_pdf`), as MCP's reference servers do, not after the app's ids
  (`Read`, `Grep`, `Glob`, #1207): the host agent has tools of those names that take its own
  paths, while an adapter's take paths in the shared folder. The engine is what is shared.

## Consequences
- A standalone tool returns what the app's tool returns, because the same code computes it; the
  app adds its own presentation (the app's `ReadPdf` text, approvals, previews) on top.
- Splitting PPTX Pages means moving `tools/office/pptx/engine/` and what it imports from
  `coscribe.tools` into `packages/`, which is the larger part of that work.
- The adapter's own tests and its wheel run in the `Standalone MCP wheel` workflow, outside the
  app's environment.
