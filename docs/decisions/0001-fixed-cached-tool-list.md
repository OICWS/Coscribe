# 0001: The agent's tool list is fixed; tools are deferred

Status: accepted (decided 2026-10, recorded 2026-10-08). See `ARCHITECTURE.md`, "Cost is part of the design".

## Context
Providers cache a prompt by prefix: system prompt, then tool definitions, then
messages. coscribe has about 100 built-in tools plus connectors, ~35k tokens of
schemas. Anything that differs between conversations before the messages
(a folder path, a connector, a secret's name) makes the provider re-read the
rest uncached.

## Decision
The tool list bound to the model is the same for every conversation. Most tools
start hidden: `search_tools` returns the ones the model asks for with their
parameters, and `use_tool(name, arguments)` runs them. Middleware rewrites the
calls so approvals, hooks, audit and the UI still see the real tool name.
Per-conversation facts (folders, global instructions, a conversation's secret names)
arrive as a note on the user's message or through a tool result, never in a tool
schema or the system prompt.

## Core list adjustment (49-27)
`RunPython` and `Skill`, when registered under the existing configuration,
are part of `CORE_TOOL_NAMES`, so ordinary deferred-tool requests can use
them without a discovery round. Their underlying arguments, risk tiers,
availability and approval/execution rules are unchanged; the snapshots
record their serialized fixed declarations. Other deferred tools and the system
prompt are unchanged. Providers already binding every built-in tool have no
additional declarations. The extra ordinary-request prefix is estimated
privately from the actual serialized tool list, including the shorter hidden
catalog in `ToolSearch`; it is not a measured provider token charge.

## Recovery exception (Bug 428)
If a Chat Completions reply claims to have stopped but its output accounting
strongly indicates missing content or tool calls, the existing model-only
retry may temporarily declare the tools from the latest successful full
search results in the current turn. The retry uses the same graph, messages,
session and approval gates. This does not add any tool to the fixed list;
ordinary requests continue to use the cached list. The exceptional request
may miss the provider's cached prefix. Exhaustion leaves the run unfinished;
completed tools are not replayed.

## Consequences
- A new tool is added to the fixed list once, in a category that is deferred
  unless it is in `CORE_TOOL_NAMES`.
- Tests pin it: the bound schemas and the system prompt must be identical across
  conversations that differ in folders and secrets (`tests/test_prompt_cache.py`,
  `tests/test_http_request.py`). `tests/tool_schemas/` lists what is sent, one file per tool
  (bound or deferred, risk tier, parameters, description hash) and one for the system
  prompt's size and hash: a change edits it in the same PR, and it is a `CODEOWNERS` path.
- Providers whose cache breaks on this (DeepSeek needs reasoning sent back) are
  handled per provider; there all built-in tools are bound up front.
