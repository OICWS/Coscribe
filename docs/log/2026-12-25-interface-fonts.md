# Two interface fonts and a shorter Chinese settings menu (shipped)

Why: The maintainer chose one consistent default face across both app languages
and a system alternative. Simplified Chinese no longer needs a preview label.

## Shipped
- Default uses the bundled Figtree first, with local Simplified Chinese script
  fallbacks or the platform's other CJK preferences; System uses the OS UI fonts.
  Both apply to the interface only, not the fonts of edited Office documents.
- Old font choices resolve to Default (Figtree + Chinese or OpenDyslexic) or
  System (Segoe UI). Reads leave existing settings intact; writes save the new choice.
- The language picker reads “简体中文”. Skills and Plugins keep their navigation
  labels and search terms without extra Chinese descriptions.

## Not verified
- Native Windows rendering, font fallback and high-DPI desktop layout.

## Follow-ups
- None.
