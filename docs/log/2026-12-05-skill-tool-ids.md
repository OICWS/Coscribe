# The skill, connector and deferral tools take their Claude Code style ids (shipped)

Why: #1207 step 2, after the file, Office, PDF, browser, web, script/agent and task tools (#1224
to #1254); decision 0063.

## Shipped
- `load_skill` is `Skill`, `read_skill_file` `ReadSkillFile`, `search_tools` `ToolSearch`,
  `use_tool` `UseTool`, `find_connector` `FindConnector`, `offer_connector` `OfferConnector` and
  `save_connector_file` `SaveConnectorFile`. Every old id is in `RENAMED`.
- The two tools bound beside the core ones are now `ToolSearch` and `UseTool`
  (`SEARCH_TOOLS_NAME`, `USE_TOOL_NAME`); the bound list is still the same for every
  conversation (decision 0001), so the provider's cache is rebuilt once. A history or a model
  reply that still says `use_tool` is renamed before it is unwrapped, as for the other families.
- The kind rules and the sub-agent's evidence filter read the original id (#1230), so they keep
  `search_tools`, `use_tool` and `read_skill_file`.

## Not verified
- On Windows (no platform-specific code). A real model run with the new names, and the prompt
  cache holding across tool calls with the renamed pair.

## Follow-ups
- The scheduled task and workflow tools, the last family, in `docs/plan.md`.
