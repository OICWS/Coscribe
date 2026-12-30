# [tools] Choose legible default ink for inherited slide backgrounds (#1359)

## Shipped

New layouts assumed dark headings and white table headers even when their backgrounds gave too little contrast. Resolve solid slide, layout and master backgrounds in order. Prefer the original default when it passes WCAG AA, otherwise use black or white. Keep explicit section colours. The generated table header uses its own fill.

## Checked

The #1474 table example reproduced dark on dark and white on mint in Chromium. Six #1470 fixture cases exercise slide, layout and master precedence at three sizes with and without templates. The 20 frontend tests include contrast checks on each populated text box across all ten layouts and explicit colour preservation. TypeScript, Ruff, mypy, boundaries and ratchet passed. Deck read on a three-slide template, median of three warm reads on Linux, took 16.83 ms on main and 9.78 ms here. This small sample does not establish a speedup. Screenshots show the table layout rendered by the editor in Chromium.

Docs checked: office-agent/src/coscribe/builtin_skills/pptx-pages/SKILL.md (The page authoring contract has not changed.)

## Not verified

Gradient and picture backgrounds, native PowerPoint and inherited template object editing. Collins merges.
