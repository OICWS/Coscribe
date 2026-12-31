# Components

Generated from `components.toml`. Run `python office-agent/scripts/slice.py <path>`
for interfaces, consumer examples and checks. A guide can be an enclosing card.

`slice.py` prints commands without running them: start each at the repository root in a
trusted checkout, after reading its prerequisites. Consumer examples and test suggestions
are starting points; direct TypeScript imports include types and re-exports. A `gap:`
line needs the full relevant suites and a check of the mapping. Exit 1 means an invalid
or unmapped path; exit 3 means the 15-file or 150k-token reading budget was exceeded:
split the reading or explain the size, and keep all relevant tests and the CI selection.

| Component | Path | Layer | Owner | Card or guide |
|---|---|---|---|---|
| `cli` | `office-agent/src/coscribe/cli.py` | cli | @OICWS | none |
| `web` | `office-agent/src/coscribe/web` | web | @OICWS | [AGENTS.md](../office-agent/src/coscribe/web/AGENTS.md) |
| `conversation` | `office-agent/src/coscribe/conversation` | conversation | @OICWS | [AGENTS.md](../office-agent/src/coscribe/conversation/AGENTS.md) |
| `coordinator` | `office-agent/src/coscribe/coordinator.py` | coordinator \| runtime_lg | @OICWS | none |
| `runtime_lg` | `office-agent/src/coscribe/runtime_lg` | coordinator \| runtime_lg | @OICWS | [AGENTS.md](../office-agent/src/coscribe/runtime_lg/AGENTS.md) |
| `workflows` | `office-agent/src/coscribe/workflows` | workflows \| code_runtime | @OICWS | [AGENTS.md](../office-agent/src/coscribe/workflows/AGENTS.md) |
| `code_runtime` | `office-agent/src/coscribe/code_runtime` | workflows \| code_runtime | @OICWS | [AGENTS.md](../office-agent/src/coscribe/code_runtime/AGENTS.md) |
| `tools` | `office-agent/src/coscribe/tools` | tools | @OICWS | [AGENTS.md](../office-agent/src/coscribe/tools/AGENTS.md) |
| `tools.office.docx` | `office-agent/src/coscribe/tools/office/docx` | tools | @OICWS | [AGENTS.md](../office-agent/src/coscribe/tools/office/docx/AGENTS.md) |
| `tools.office.doc` | `office-agent/src/coscribe/tools/office/doc` | tools | @OICWS | [AGENTS.md](../office-agent/src/coscribe/tools/office/doc/AGENTS.md) |
| `tools.office.xlsx` | `office-agent/src/coscribe/tools/office/xlsx` | tools | @OICWS | [AGENTS.md](../office-agent/src/coscribe/tools/office/xlsx/AGENTS.md) |
| `tools.office.pdf` | `office-agent/src/coscribe/tools/office/pdf` | tools | @OICWS | [AGENTS.md](../office-agent/src/coscribe/tools/office/pdf/AGENTS.md) |
| `tools.office.pptx` | `office-agent/src/coscribe/tools/office/pptx` | tools | @OICWS | [AGENTS.md](../office-agent/src/coscribe/tools/office/pptx/AGENTS.md) |
| `tools.exec` | `office-agent/src/coscribe/tools/exec` | tools | @OICWS | [AGENTS.md](../office-agent/src/coscribe/tools/exec/AGENTS.md) |
| `tools.web` | `office-agent/src/coscribe/tools/web` | tools | @OICWS | [AGENTS.md](../office-agent/src/coscribe/tools/web/AGENTS.md) |
| `tools.bookkeeping` | `office-agent/src/coscribe/tools/bookkeeping` | tools | @OICWS | [AGENTS.md](../office-agent/src/coscribe/tools/bookkeeping/AGENTS.md) |
| `runtime` | `office-agent/src/coscribe/runtime` | runtime \| config | @OICWS | [AGENTS.md](../office-agent/src/coscribe/runtime/AGENTS.md) |
| `runtime.models` | `office-agent/src/coscribe/runtime/models` | runtime \| config | @OICWS | [AGENTS.md](../office-agent/src/coscribe/runtime/models/AGENTS.md) |
| `browser_viewport` | `office-agent/src/coscribe/browser_viewport.py` | runtime \| config | @OICWS | none |
| `workflow_spec` | `office-agent/src/coscribe/workflow_spec` | runtime \| config | @OICWS | [AGENTS.md](../office-agent/src/coscribe/workflow_spec/AGENTS.md) |
| `config` | `office-agent/src/coscribe/config.py` | runtime \| config | @OICWS | none |
| `thread_paths` | `office-agent/src/coscribe/thread_paths.py` | runtime \| config | @OICWS | none |
| `file_history` | `office-agent/src/coscribe/file_history.py` | runtime \| config | @OICWS | none |
| `state_files` | `office-agent/src/coscribe/state_files.py` | runtime \| config | @OICWS | none |
| `tool_titles` | `office-agent/src/coscribe/tool_titles.py` | runtime \| config | @OICWS | none |
| `needs_permission` | `office-agent/src/coscribe/needs_permission.py` | runtime \| config | @OICWS | none |
| `frontend` | `office-agent/frontend` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.artifacts` | `office-agent/frontend/src/components/artifacts` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.browser` | `office-agent/frontend/src/components/browser` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.chatlog` | `office-agent/frontend/src/components/chatlog` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.design` | `office-agent/frontend/src/components/design` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.doc` | `office-agent/frontend/src/components/doc` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.dock` | `office-agent/frontend/src/components/dock` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.environment` | `office-agent/frontend/src/components/environment` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.files` | `office-agent/frontend/src/components/files` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.onboarding` | `office-agent/frontend/src/components/onboarding` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.problemReport` | `office-agent/frontend/src/components/problemReport` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.sessions` | `office-agent/frontend/src/components/sessions` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.settings` | `office-agent/frontend/src/components/settings` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.slides` | `office-agent/frontend/src/components/slides` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `frontend.workflow` | `office-agent/frontend/src/components/workflow` | ui | @OICWS | [AGENTS.md](../office-agent/frontend/AGENTS.md) |
| `desktop` | `office-agent-desktop` | ui | @OICWS | [README.md](../office-agent-desktop/README.md) |
| `coscribe-dashboard` | `office-agent/packages/coscribe-dashboard` | engine | @OICWS | [README.md](../office-agent/packages/coscribe-dashboard/README.md) |
| `coscribe-pdf` | `office-agent/packages/coscribe-pdf` | engine | @OICWS | [README.md](../office-agent/packages/coscribe-pdf/README.md) |
| `coscribe-pptx` | `office-agent/packages/coscribe-pptx` | engine | @OICWS | [README.md](../office-agent/packages/coscribe-pptx/README.md) |
| `coscribe-xlsx` | `office-agent/packages/coscribe-xlsx` | engine | @OICWS | [README.md](../office-agent/packages/coscribe-xlsx/README.md) |
| `coscribe-docx` | `office-agent/packages/coscribe-docx` | engine | @OICWS | [README.md](../office-agent/packages/coscribe-docx/README.md) |
| `coscribe-mcp` | `office-agent/packages/coscribe-mcp` | adapter | @OICWS | [README.md](../office-agent/packages/coscribe-mcp/README.md) |
