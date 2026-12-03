<div align="center">

<img src="site/logo.svg" width="72" alt="Coscribe logo">

<h1>Coscribe</h1>

<p><b>A local assistant for office work that checks what it makes.</b><br>
Word, Excel, PowerPoint and PDF files, the web and your tools, on your own computer with only a model API key.</p>

<p>
<a href="docs/scores/README.md"><img src="https://img.shields.io/badge/OfficeVal-0.66%20mean%20·%2024%20dev%20tasks-2a78d6?style=flat-square" alt="OfficeVal: 0.66 mean completion on 24 dev tasks"></a>
<a href="docs/scores/README.md"><img src="https://img.shields.io/badge/SpreadsheetBench-85%2F100%20dev-2f7d4a?style=flat-square" alt="SpreadsheetBench Verified: 85 of 100 dev tasks"></a>
<a href="docs/scores/README.md"><img src="https://img.shields.io/badge/DocOps-8%2F10%20trial-6a4db3?style=flat-square" alt="DocOps: 8 of 10 in a dev trial"></a>
<br>
<a href="https://github.com/OICWS/coscribe/actions/workflows/office-agent-ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/OICWS/coscribe/office-agent-ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a>
<a href="https://github.com/OICWS/coscribe/releases"><img src="https://img.shields.io/github/v/release/OICWS/coscribe?include_prereleases&style=flat-square&label=release" alt="Latest release"></a>
<img src="https://img.shields.io/badge/desktop-Windows-0078d4?style=flat-square" alt="Desktop app for Windows">
<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-555?style=flat-square" alt="MIT license"></a>
</p>

<p><a href="https://github.com/OICWS/coscribe/releases">Download</a> · <a href="https://oicws.github.io/Coscribe/">Website</a> · <a href="https://oicws.github.io/Coscribe/docs/">User docs, in nine languages</a> · <a href="docs/scores/README.md">How the scores were measured</a></p>

<img src="site/media/coscribe-film-poster.jpg" width="760" alt="Coscribe beside a sales workbook it built: a chart, a key figure and its findings">

</div>

## Office quality, measured

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/scores/office-dark.svg">
  <img src="docs/scores/office-light.svg" width="760" alt="OfficeVal 0.66 mean completion on 24 of 34 dev tasks; SpreadsheetBench Verified 85 of 100 dev tasks; DocOps 8 of 10 in a dev trial">
</picture>
</p>

| Benchmark | Score | Sample | Date | Record |
|---|---|---|---|---|
| OmegaUse OfficeVal | 0.66 mean completion | 24 of 34 dev tasks; picture-to-slide tasks left out | 2026-12-02 | [scores](docs/scores/README.md#officeval-24-dev-tasks-2026-12-02) |
| OmegaUse OfficeVal | 0.48 mean completion | all 93 gradable tasks, on older code | 2026-11-25 | [log](docs/log/2026-11-25-external-benchmarks.md) |
| SpreadsheetBench Verified | 85 of 100 correct | 100 dev tasks, first attempt at each | 2026-11-28 | [log](docs/log/2026-11-28-spreadsheetbench-all-dev.md) |
| DocOps | 8 of 10 pass | 10-task dev trial | 2026-12-02 | [log](docs/log/2026-12-02-docops-runner.md) |

Every run uses DeepSeek V4.1 Flash with reasoning effort `low` (the eval runner's default), and each benchmark's own checker grades the files. Dev tasks
are the ones we tune against; the held-out tasks run once, when a version is frozen.
[How the scores were measured](docs/scores/README.md).

## Get started on Windows

1. Download the portable build from [GitHub Releases](https://github.com/OICWS/coscribe/releases)
   (currently the `beta` pre-release), unzip it anywhere and start `Coscribe.exe`. Nothing is
   installed. The build is not code-signed yet, so Windows SmartScreen warns on the first start:
   choose **More info → Run anyway**.
2. Open **Settings › Providers**, pick a model service and paste its API key (or add any
   OpenAI-compatible service yourself).
3. On the first start, choose a **workspace**, the folder you work in (`Documents\Coscribe` is
   suggested). Another can be picked under the message box. Then ask.

The desktop app adds what a browser tab can't: the built-in browser panel, the taskbar flashing
when a conversation needs you, and keeping the computer awake while a task runs. To build it
yourself, see [`office-agent-desktop/`](office-agent-desktop/).

## What makes it different

| | |
|---|---|
| 📄 **Office documents done properly** | Real `.docx`, `.xlsx` and `.pptx` files with native charts, formulas computed and written in, tracked changes and comments. Every file is rendered and its pages checked, so the model sees what it made rather than guessing. Microsoft Office or WPS on your machine draws the previews; LibreOffice is optional. Word pages, Excel sheets and slides open read-only beside the conversation. An existing PDF can be changed too: pages added, removed or moved, page numbers redone, its title and author kept. |
| 🧩 **Artifacts beside the chat** | Docs, slide decks, designs (a canvas of boards you present or export as PNG) and data dashboards open in a panel next to the conversation, where you edit them, and are all listed on the Artifacts page. |
| 🌐 **A browser the AI uses in front of you** | In the desktop app Coscribe has its own browser with your sign-ins kept. The AI fills whole forms, uploads and downloads files, saves tables across pages as CSV and pages as PDF, and hands a sign-in or a captcha back to you. You can take over at any moment, point at an element, or mark up a screenshot and send it. Each site has a level in the workspace: used without asking, asked about first, or kept out. |
| 🔁 **Work that repeats becomes a task** | A conversation that worked can be saved as a workflow of fixed steps that runs on a schedule, when a file arrives in a folder, when something new shows up in a connector, or when another program sends an event. You choose how much the AI may decide on its own, from fixed steps to self-healing (a failed browser step is redone on the page as it is now) to fully autonomous. A task can also watch a page and tell you when a price or status changes. Every run ends with a report. |
| 🛡️ **You stay in control** | Four permission modes (Manual, Accept Edits, Plan, and Auto, where a reviewer model approves on your behalf), and a fifth, Bypass, that asks for nothing once Settings allows it. An approval card can allow similar calls for the rest of the conversation. Plans can be reviewed and edited before work starts, and any sent message can be rewound or edited. A workspace can add its own allow, ask and deny rules in `.coscribe/settings.json`. On Windows, scripts run in an isolated sandbox that reaches only the folders you allowed. Every decision goes to an audit log. |
| ✅ **Checks its own work** | A separate reviewer with read-only tools checks finished documents against what the scripts actually returned, so a figure nothing produced stands out. Larger jobs are split across sub-agents. |
| 🔌 **Your models** | Anthropic, OpenAI and Gemini directly, and any OpenAI-compatible API (Chat Completions or Responses) or Azure OpenAI deployment, with presets for DeepSeek, Kimi, GLM, Qwen, Doubao, OpenRouter, Mistral, Groq, local runners (Ollama, LM Studio) and more. Settings › Providers tests a model in one click: whether it can call a tool and use the result. Prompt caching is tuned per provider, and the tokens each turn used are shown. |
| 🧠 **Connectors, plugins and memory** | Hosted services you sign in to once in your own browser (no app to register), and files a connector hands back saved whole into the workspace. Skills and plugins in the Claude and Codex format, which you can read before adding, add from a GitHub repository's marketplace, and export as a `.zip`. Global instructions plus notes a workspace folder keeps for itself. A workspace folder can also name its own connectors in `.coscribe/mcp.json`, used once you accepted them. |
| 💻 **Code when you need it** | Programming tasks can be handed to Codex, an optional module downloaded on first use. |

<details>
<summary><b>Run it from source</b></summary>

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

## Repository

| Path | |
|---|---|
| `office-agent/` | The Python backend, the React frontend and the tests |
| `office-agent-desktop/` | The Electron desktop shell |
| `docs/` | Engineering docs: the plan, decisions, the log of what shipped |
| `site/` | The project website (GitHub Pages) |

## Contributing

Developers and AI coding sessions: start with [`CLAUDE.md`](CLAUDE.md) (a map
of the code and what to read first) and [`CONTRIBUTING.md`](CONTRIBUTING.md).
Before every change run `cd office-agent && bash scripts/check.sh`.

Security issues: see [`SECURITY.md`](SECURITY.md). Behaviour in the project:
[`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).

## License

[MIT](LICENSE)
