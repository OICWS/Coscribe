# Plugins 1 · source selection and compatibility

Local review branch based on 3a9ff6f17. Decision 0058 is still proposed. This work leaves
issue #1341, Batch 48, the Office plugins and PPT #2083 with their owners. The open change
#2092 also exercises plugin sources, so the marketplace regression cases live in a separate
test file. No edits to that change, its marketplace files or its tests.

## Coordination for dots before integration

- The settings API adds provenance, source selection and support information. Existing calls
  by name address the selected copy. A skill's enablement remains the existing setting.
  A connector remains a separately authorized connection, including when a skill mentions it.
- The skill resolver is shared by the settings routes, slash commands, conversations, the
  coordinator's existing skill input and transcript references. Review those call sites
  together. Leave the production prompt text, fixed provider schemas and approval policies
  unchanged. The coordinator and web application require independent review.
- Stage 1 defines the switches under the existing skills router. Browser starts enabled and
  Computer Use starts disabled. Stage 2 consumes these fields and keeps the previous connector
  deep links. Stage 3 exercises fixed synthetic pages with no new model tool or permission.
- These changes are for review only. No merge, policy change, outbound coordination message
  or update of the shared schedule is part of this branch.

The same skill candidate function now selects a root or its immediate children in the Git
tree and on disk. The download excludes undeclared sibling skills. Installation verifies
the staged set before publishing it. Settings shows all copies, while only a selected copy
is callable. Uploading a package can leave it with zero skills. Hooks, commands, agents,
MCP and connector declarations are metadata only and do not enter the runtime.

The new inventory tests failed on the base with a missing conflict field, a rejected
metadata-only package and a hidden built-in collision. The initial local run of the skills,
web skills, inventory and module card suites passed 123 cases. The source fixtures cover
the five Anthropic packages and the three OpenAI subsets, plus digest and scope failures.

## Review notes

[Issue #2095](https://github.com/OICWS/Coscribe/issues/2095) tracks the shared interfaces and
the overlap with #2084 in `tools/web/AGENTS.md`. Reconcile that dependency list with its
owner before merging. The two new public entries `SkillInventory` and `PluginSwitches`
replace `skill_source` and `SKILL_SOURCE_MARKER` in the tools wildcard exports. Both old
names remain available through explicit imports. Check external wildcard users before integration.

The mixed-folder regression matrix first lost 31 of 63 combinations. A lone root
`SKILL.md` keeps its previous handling. With sibling component declarations it now has
a package identity. Slash commands and skill loading use the same selected source.
Switching Browser off removes its tools from the discoverable catalog and from deferred
discovery on the next turn. All 24 tools check the setting at call time, including cached
references. Fixed model schemas and existing site permission levels stay intact.

## Independent verification and corrections

- On upgrade, preserve the existing Settings priority for bundled skills. For user copies
  preserve the previous model's last standalone copy, otherwise the first plugin copy.
  Four standalone and plugin orderings were compared against the base checkout. An explicit
  choice takes precedence. Old manifests without a skills field keep their conventional
  skills directory even if they also have a root skill. An explicit empty list stays empty.
- Preserve disabled state through replacement. Removing a selected skill with a surviving
  duplicate switches that name off until the user enables it. Removing an inactive copy
  leaves the chosen copy intact. An old settings window attempting to change a different
  active copy gets HTTP 409. Calls without source IDs retain legacy name lookup.
- Reindex old recursive caches at their recorded commit on visiting Discover. An offline
  failure keeps the saved pin for a retry and shows an unavailable entry. File requests
  and installations supplied with a reviewed commit reject a changed source.
- A separate reviewer found that delegated and workflow agents could still discover a
  blocked Browser tool. The shared deferred search index now excludes wrappers for
  disabled plugins. The parent, child and both workflow searches were tested independently.
  The fixed provider tool order and schemas were checked separately. Review this
  `runtime_lg/tool_deferral.py` change with the owners of the shared tool contract.
