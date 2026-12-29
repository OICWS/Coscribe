<div align="center">

<img src="site/logo.svg" width="72" alt="Coscribe logo">

<h1>Coscribe</h1>

<p><b>A local assistant for office work that checks what it makes.</b><br>
Word, Excel, PowerPoint and PDF files, the web and your tools, on your PC with a local model or a provider API key.</p>

<p>
<a href="docs/scores/README.md"><img src="https://img.shields.io/badge/OfficeVal-0.69%20mean%20·%2034%20dev%20tasks-2a78d6?style=flat-square" alt="OfficeVal: 0.69 mean completion on 34 dev tasks"></a>
<a href="docs/scores/README.md"><img src="https://img.shields.io/badge/SpreadsheetBench-88%2F100%20dev-2f7d4a?style=flat-square" alt="SpreadsheetBench Verified: 88 of 100 dev tasks"></a>
<a href="docs/scores/README.md"><img src="https://img.shields.io/badge/DocOps-66%2F106%20dev-6a4db3?style=flat-square" alt="DocOps: 66 of 106 dev tasks"></a>
<br>
<a href="https://github.com/OICWS/coscribe/actions/workflows/office-agent-ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/OICWS/coscribe/office-agent-ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a>
<a href="https://github.com/OICWS/coscribe/releases"><img src="https://img.shields.io/github/v/release/OICWS/coscribe?include_prereleases&style=flat-square&label=release" alt="Latest release"></a>
<img src="https://img.shields.io/badge/desktop-Windows-0078d4?style=flat-square" alt="Desktop app for Windows">
<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-555?style=flat-square" alt="MIT license"></a>
</p>

<p><a href="https://github.com/OICWS/coscribe/releases/tag/beta">Download</a> · <a href="https://oicws.github.io/Coscribe/">Website</a> · <a href="https://oicws.github.io/Coscribe/docs/">User docs, in English and Chinese</a> · <a href="docs/scores/README.md">How the scores were measured</a></p>

<img src="site/media/coscribe-film-poster.jpg" width="100%" alt="Coscribe beside a sales workbook it built: a chart, a key figure and its findings">

</div>

## Office quality, measured

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/scores/office-dark.svg">
  <img src="docs/scores/office-light.svg" width="100%" alt="OfficeVal 0.69 mean completion on all 34 dev tasks; SpreadsheetBench Verified 88 of 100 dev tasks; DocOps 66 of 106 dev tasks">
</picture>

| Benchmark | Score | Sample | Date | Record |
|---|---|---|---|---|
| OmegaUse OfficeVal | 0.69 mean completion | all 34 dev tasks | 2026‑12‑20 | [scores](docs/scores/README.md#all-dev-tasks-2026-12-20) |
| OmegaUse OfficeVal | 0.48 mean completion | all 93 gradable tasks, on older code | 2026‑11‑25 | [log](docs/log/2026-11-25-external-benchmarks.md) |
| SpreadsheetBench Verified | 88 of 100 correct | 100 dev tasks, first attempt at each | 2026‑12‑20 | [scores](docs/scores/README.md#all-dev-tasks-2026-12-20) |
| DocOps | 66 of 106 pass | all 106 dev tasks | 2026‑12‑20 | [scores](docs/scores/README.md#all-dev-tasks-2026-12-20) |

<sub>Every run uses DeepSeek V4.1 Flash with reasoning effort <code>low</code> (the eval runner's default), and each
benchmark's own checker grades the files. Dev tasks are the ones we tune against; the held-out tasks run once, when a
version is frozen. <a href="docs/scores/README.md">How the scores were measured</a>.</sub>

## Get started on Windows

1. Under **Assets** on the [Windows beta release page](https://github.com/OICWS/coscribe/releases/tag/beta),
   download `coscribe-desktop-windows-portable.zip`. The **Source code (zip)** archive is for developers.
   Extract the portable ZIP and open `Coscribe.exe`. The build is unsigned. If Windows SmartScreen
   warns you, check the download source before choosing **More info → Run anyway**.
2. Choose a **workspace**, the folder you work in (`Documents\Coscribe` is suggested). Another
   can be picked under the message box later.
3. The optional tour ends in **Settings › Providers**. Add a hosted provider with its API key
   or [set up a local model](https://oicws.github.io/Coscribe/docs/en/get-started/providers/#run-a-model-on-your-pc)
   with Ollama or LM Studio. Choose a default model and start a conversation.
   Replay the tour from **Getting started** at the bottom of the sidebar.

A hosted model receives your messages, relevant file contents and tool results. Local inference
keeps model requests on your PC. Web searches, browser actions, connectors and scripts with
network access can still [send data to other services](https://oicws.github.io/Coscribe/docs/en/help/privacy-and-safety/).

The desktop app adds what a browser tab can't: the built-in browser panel, the taskbar flashing
when a conversation needs you, and keeping the computer awake while a task runs.
**Settings › General › Desktop app** shows the running version and lets you turn
off optional update checks. Only explicitly identified stable builds check public
release information; there is no automatic download or installation. To build it
yourself, see [`office-agent-desktop/`](office-agent-desktop/).

## Use Coscribe from another agent

The standalone server is released separately from the Windows beta. With [uv](https://docs.astral.sh/uv/),
install [Coscribe MCP 0.2.1 from PyPI](https://pypi.org/project/coscribe-mcp/0.2.1/):

```bash
uv tool install coscribe-mcp==0.2.1
```

See the [client setup guide](office-agent/packages/coscribe-mcp/README.md#install-the-server)
to connect your MCP client.

The [standalone Coscribe MCP server](office-agent/packages/coscribe-mcp/README.md) lets other
agents read PDFs, check presentations and validate Dashboard sources. Over local stdio they can
also build PowerPoint decks, edit existing presentations in new copies and export a Dashboard as one offline HTML file. Coscribe
adds a live Dashboard panel that shows the sources behind each figure. Claude Code and Codex can
install the PPTX Pages, PPTX Editing and Dashboard plugins from this repository's marketplace; the server's
README says how. Coscribe includes the [PDF forms plugin](plugins/pdf/README.md).
Claude Code and Codex can install the same plugin from the marketplace.

## What makes it different

<table>
<tr>
<td width="50%" valign="top">
<h3>📄 Office documents done properly</h3>
<p>Real <code>.docx</code>, <code>.xlsx</code> and <code>.pptx</code> with native charts, computed formulas, tracked changes and comments. Coscribe checks what each format supports, including page layout when rendering is available, and reports which checks could not run. Existing PDFs can be reordered, renumbered and extended.</p>
</td>
<td width="50%" valign="top">
<h3>✅ Checks its own work</h3>
<p>A separate reviewer with read-only tools checks finished documents against what the scripts actually returned, so a figure nothing produced stands out. Larger jobs are split across sub-agents.</p>
</td>
</tr>
<tr>
<td valign="top">
<h3>🧩 Artifacts beside the chat</h3>
<p>Docs, slide decks, designs and data dashboards open in a panel next to the conversation, where you edit them, and are all listed on the Artifacts page.</p>
</td>
<td valign="top">
<h3>🌐 A browser the AI uses in front of you</h3>
<p>Its own browser with your sign-ins kept: it fills forms, moves files and saves tables as CSV, and hands a sign-in or a captcha back to you. Take over at any moment.</p>
</td>
</tr>
<tr>
<td valign="top">
<h3>🔁 Work that repeats becomes a task</h3>
<p>Save a conversation as a workflow that runs on a schedule, when a file arrives, or on an event, from fixed steps to self-healing to fully autonomous. Every run ends with a report.</p>
</td>
<td valign="top">
<h3>🛡️ You stay in control</h3>
<p>Manual, Accept Edits, Plan, Auto and Bypass modes, per-workspace rules in <code>.coscribe/settings.json</code>, and an audit log of every decision. If Windows <a href="https://oicws.github.io/Coscribe/docs/en/workspaces/workspaces/#scripts-and-isolation">script isolation</a> fails, scripts stay off unless you opt in to running them with your account’s permissions.</p>
</td>
</tr>
<tr>
<td valign="top">
<h3>🔌 Your models</h3>
<p>Anthropic, OpenAI and Gemini directly, any OpenAI-compatible API or Azure OpenAI, with presets for DeepSeek, Kimi, GLM, Qwen, OpenRouter, Ollama and more. Test a model in one click.</p>
</td>
<td valign="top">
<h3>🧠 Connectors, plugins and memory</h3>
<p>Hosted services you sign in to once in your own browser. Skills and plugins in the Claude and Codex format. Global instructions plus notes each workspace keeps for itself.</p>
</td>
</tr>
</table>

Programming tasks can be handed to Codex, an optional module downloaded on first use.
[`office-agent/README.md`](office-agent/README.md) describes every feature in detail.

## For developers

<details>
<summary><b>Run it from source</b> (a web UI in your own browser)</summary>

The same app also runs as a web UI in your own browser, without the built-in
browser panel (Coscribe is developed and verified on Windows):

```bash
cd office-agent
python3 -m venv .venv && source .venv/bin/activate   # Windows: .\.venv\Scripts\Activate.ps1
pip install uv && python scripts/install_locked.py --extra dev --extra web   # the versions in uv.lock
cp .env.example .env                                   # add a model API key
(cd frontend && npm install && npm run build)
coscribe-web                                           # the web UI on http://127.0.0.1:8000
```

[`office-agent/README.md`](office-agent/README.md) has the full setup and every
feature in detail.

</details>

| Path | |
|---|---|
| `office-agent/` | The Python backend, the React frontend and the tests |
| `office-agent-desktop/` | The Electron desktop shell |
| `plugins/` | Plugins for Claude Code and Codex, including [PDF forms](plugins/pdf/README.md) |
| `docs/` | Engineering docs: the plan, decisions, the log of what shipped, the scores |
| `site/` | The project website (GitHub Pages) |

Developers and AI coding sessions: start with [`CLAUDE.md`](CLAUDE.md) (a map of the code and what
to read first) and [`CONTRIBUTING.md`](CONTRIBUTING.md). Check your setup with
`cd office-agent && bash scripts/check.sh --fast`; run it and the tests for what you touched
before pushing.
Security issues: [`SECURITY.md`](SECURITY.md).
Behaviour in the project: [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).

<div align="center">
<sub>Released under the <a href="LICENSE">MIT license</a>.</sub>
</div>
