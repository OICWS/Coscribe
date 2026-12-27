# Plugins 4 · acceptance and review

[Issue #2095](https://github.com/OICWS/Coscribe/issues/2095) tracks these local changes against
`3a9ff6f17c6f5e0592936d51e7a5accffb72174b`. They extend the existing folder loader under
proposed decision 0058. The review bundle accompanies this branch and contains numbered
screenshots, upstream checks, reproduction logs and the four patches.

## Acceptance gates

1. A package has a source and a path. An installed skill has its own relative path within
   that source. Check resolution before testing the UI. Name-only legacy requests use the
   selected copy. Explicit IDs disambiguate read, export and removal operations. Turning a
   stale selection on or off fails. A refreshed marketplace cannot install different bytes
   using an earlier preview's commit.
2. A package can describe six component types. The 63 nonempty combinations are inventory
   cases. Existing skills and separately connected services retain their own execution
   paths. Installing a declaration cannot run local MCP, register hooks, commands or agents,
   connect an account, or grant access. Browser uses existing workspace and site grants.
3. An upgrade must respect existing choices and disabled skills. A selected copy that is
   removed leaves a surviving alternative off. Computer Use starts off, requires separate
   consent for every local rehearsal and stays outside the shipping application.
4. Independent reviewers used disposable state and returned failures to the implementation
   thread. Recheck shared interfaces with dots before integration. The dependency note in
   `tools/web/AGENTS.md` overlaps #2084. Keep Batch 48, the independent Office plugins
   and PPT #2083 separate. No production prompt, fixed list, approval or sandbox change.

## Failure and retest evidence

| Check | Observed failure | Retest |
| --- | --- | --- |
| Legacy discovery | A saved recursive index listed two skills, one of them excluded | Only the included skill appeared in Discover, details, download and the installed count. Failure to verify retains the old pin for retry. |
| Folder classification | A root skill hid other components in 31 combinations | 63 of 63 combinations passed. Four user-copy orderings matched the base model. Built-in collisions use Settings priority until the person selects another source. |
| Same-name actions | The first window could remove or disable a copy chosen by the second | Source-specific preview and export matched. Stale toggle returned 409. Deletion left the other copy intact. Replacement of a disabled skill kept it off. |
| Concurrent revision change | A preview of one commit installed the next one after a second window refreshed the source | Old preview returned 409 and Add returned 400. No new directory existed until the new version was reviewed. |
| Frontend | Two same-name packages became one row | 77 settings and localization tests passed, plus the focused revision and locale rerun. Fourteen feature-index tests passed. |
| Browser search | The parent stopped advertising OpenPage but delegation and workflows still listed it | All four search indexes omitted it. A simulated fixed provider retained all 151 ordered tool names. Metadata, signatures and converted schemas matched for 24 Browser tools. |
| Isolation | Resource and observation guards were missing in the initial lab | Nine offline tests passed, including cancellation, switch revocation and an exact saved-pixel check after reload. |

The integrated run passed 327 backend cases. A final focused run passed 35 web cases.
Independent reruns passed 93 identity and compatibility checks, 44 access and contract
checks, 37 connector checks and nine isolated lab checks. The suites overlap. An independent
six-component upload audit detected no subprocess, DNS lookup or network connection and no
switch file change. Allow, ask and block settings were preserved for a synthetic connector.

## Source and licensing record

| Pinned source | Scope and license |
| --- | --- |
| [anthropics/skills](https://github.com/anthropics/skills/tree/719bc4d770751e89b8937629f83a2f87bcdef070) | Five manifest subsets yielded 4, 12, 1, 1 and 1. Eighteen skill licenses read Apache-2.0. A skill-level license was missing for doc-coauthoring. Check third-party notices separately. The existing curated pin was unchanged. |
| [openai/plugins](https://github.com/openai/plugins/tree/e9ae26d8afef9899c8e7cf6b3d50b1755d337cf3) | plugin-eval 5 and zoom 27 declare MIT. data-analytics 15 declares Proprietary. The regression fixtures use synthetic content. Thirteen Zoom names differ from their paths. |
| [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins/tree/8444efcd48f7012f09797778a36a33e73d0861f4) | Existing curated Legal entry, Apache-2.0 according to the bundled catalog. Its six skills were previewed and installed in disposable state. The existing catalog endpoint retains the built-in commit and SHA-256 checks. |
| [claude-quickstarts](https://github.com/anthropics/claude-quickstarts/tree/9089c6a3c9cee90dcc882aacad5a7b79589d890d) | MIT. Ported the image sizing and tile count functions only. |
| [openai-cua-sample-app](https://github.com/openai/openai-cua-sample-app/tree/6dd34b40acc1d002696ccd41aaf0a1f2f2be290c/labs) | MIT. Sixteen unchanged synthetic page resources, used locally for board, form and drawing outcomes. |

The eight marketplace examples used real pinned metadata and 66 checked skill files for
inspection. Install tests used synthetic equivalents. Git blob checks compare the files
with a pinned tree. They do not establish a trusted publisher or service access.
The [lab notices](../../office-agent-desktop/scripts/computer-use/NOTICE.md) include links to
both license copies. Distinguish the MIT examples from closed product implementations.

## Reproduce

From `office-agent` with locked development and web dependencies installed, run the following.

```sh
python -m pytest -q tests/test_plugin*.py tests/test_builtin_plugins.py \
  tests/test_skill_catalog.py tests/test_skills_tool.py tests/web/test_plugin*.py \
  tests/web/test_skills.py tests/test_browser*tool.py tests/test_module_cards.py \
  tests/test_tool_schema_snapshot.py tests/test_tool_deferral.py
ruff check src tests packages
mypy src packages/coscribe-*/src
lint-imports
python scripts/ratchet.py --enforce
cd frontend
npm test -- src/components/settings src/lib/i18n.test.ts --maxWorkers=1
npm test -- src/components/featureIndexes.test.ts --maxWorkers=1 --testTimeout=60000
npm run build
```

Use a disposable backend and model stub for the settings tests. Inspect connector discovery,
the built-in skill off/on menu, persisted language and the Legal preview and Add flow.
See [settings screenshots and checks](2026-12-27-unified-plugins-settings.md) and the
[lab procedure](2026-12-27-browser-computer-lab.md). The 15 UI captures cover English,
Simplified Chinese, dark and light themes, narrow windows, success, failure, permissions
and simulated version changes. No real account was used. The results cover Linux Chromium.
The separate account setup flows, native Electron, Windows, real model accuracy and actual
desktop integration remain outside this evidence. Updates require explicit replacement.
