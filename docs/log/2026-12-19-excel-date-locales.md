# Use the workbook's explicit date language in Excel previews (shipped)

Two cells contained the same date but requested different languages. The preview skipped both locale tags and used English names.

## Shipped

- The existing date tokenizer recognizes French and Simplified Chinese locale tags for full weekday names and the French full month name. Quoted text stays literal.
- The Web attachment regression opens regional-format-controls.xlsx in en-US and zh-CN Chromium without sending a message. It checks both languages alongside numeric and literal controls, elapsed hours and unchanged workbook bytes.

## Not verified

- Windows desktop rendering and other locale tags or abbreviated names.

## Follow-ups

- None for bug 14.
