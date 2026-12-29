# Fill PDF forms with the built-in plugin (shipped)

Coscribe includes the same [PDF forms plugin](../../plugins/pdf/README.md)
that Claude Code and Codex install. Other PDF work stays with the app's tools.

## Shipped
- `/pdf-forms` is on by default. Switching it off in Settings removes its
  one-line description from the next model request. Anthropic's original
  `/pdf` is a separate marketplace install with its own switch.
- A test compares both plugin folders by path and file contents, including
  the hidden manifests. The desktop build ships the scripts as source files
  so RunPython can open them.
- Both copies now read the layout JSON as UTF-8. Tests reproduce the
  Windows-1252 decoding failure with Chinese field labels.
- After W5 the default system prompt grew by 32 characters, about 8 tokens
  by the snapshot estimate. The template and tool definitions are unchanged.
  Account for this when retesting [bug 428](https://github.com/OICWS/Coscribe/issues/2065).
- With both skills enabled, Gemini 3.5 Flash-Lite chose `pdf-forms` to fill
  a form, read a notice with `Read` and chose `pdf` to merge two files.
  Each task ran once in a fresh chat. The two skill checks ended at selection.

## Not verified
- Windows and Adobe Acrobat. Linux checks used standard and XFA-enabled PDFium.
