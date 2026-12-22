# App language store and message formatting (partly shipped)

Why: The renderer needs the same language after the desktop app changes ports.

## Shipped
- The appearance store reads the saved UI language and updates the document, default font, React tree and optional desktop bridge without remounting.
- English and Simplified Chinese JSON supply typed messages and React slots. Shared number, date and relative time formatters follow the choice.

## Not verified
- Native Windows menus and dialogs require the desktop change in #1706.

## Follow-ups
- #1705 adds the General control, Settings translations and browser verification. #1701 tracks the glossary and later areas.
