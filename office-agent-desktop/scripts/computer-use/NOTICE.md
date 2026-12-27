# Local Computer Use validation

| Source | Revision | Reuse | License |
| --- | --- | --- | --- |
| [OpenAI CUA sample labs](https://github.com/openai/openai-cua-sample-app/tree/6dd34b40acc1d002696ccd41aaf0a1f2f2be290c/labs) | `6dd34b40acc1d002696ccd41aaf0a1f2f2be290c` | The HTML, CSS and JS under `labs/{booking,kanban,paint}-lab-template`, including the paint editor. Unmodified static test pages. | [MIT](LICENSE-OpenAI.txt), © 2025 OpenAI |
| [Anthropic Quickstarts image sizing](https://github.com/anthropics/claude-quickstarts/blob/9089c6a3c9cee90dcc882aacad5a7b79589d890d/computer-use-best-practices/computer_use/image.py) | `9089c6a3c9cee90dcc882aacad5a7b79589d890d` | `target_image_size` and tile counting translated to JavaScript in `image.cjs`, with fixed lab budgets and dimension checks. | [MIT](LICENSE-Anthropic.txt), © 2023 Anthropic |

The validation harness uses the existing Coscribe browser driver. These fixtures stay outside the desktop distribution. The demo does not launch an upstream agent, call a model or use a desktop account.
