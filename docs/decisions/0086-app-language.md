# 0086: The UI is offered in English and Simplified Chinese

Status: accepted (2026-12-19, Collins, #1701). Merge after the 0.2.0 release.

## Context
Someone who prefers Chinese menus may still work in English or another language.
Choosing a language for the controls should leave the conversation alone.

## Decision
Settings → General offers English (the default regardless of the system language)
and Simplified Chinese. Show “简体中文（预览）” until the rollout is complete.
Save the choice as `COSCRIBE_UI_LANGUAGE` (`en` or `zh-CN`) in `.env` and apply it
immediately, including native menus and dialogs.

Replies continue to follow the user's input. Keep the language out of the fixed,
provider-cached system prompt and tool definitions (decision 0001).

## Consequences
- Use a small frontend translation module with per-area JSON files and a separate
  table in the desktop shell. Both languages ship together without a new dependency.
- Store keys at module scope and translate when rendering or building a menu so a
  change takes effect without restarting the app.
- Codex writes the translations. Collins reviews the wording in screenshots and
  approves the glossary with General before work starts on the remaining areas.
- Backend errors and notices, model and tool names, file formats, shortcuts, the
  installer and user guides stay unchanged in this batch. Chinese guides keep each
  label in English until its part of the UI has been translated.

Retired wording: "UI text is English only.", "English in every language, so a translation keeps the label in English and says what it does."
