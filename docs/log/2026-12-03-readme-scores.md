# The README shows the office benchmark scores, each with its record (shipped)

Why: the scores were only in eval logs and threads. The README now leads with them, as badges and
a score card, and every number says its sample and date and links to where it came from.

## Shipped
- `README.md`: a centred header (logo, one line, score badges, CI, release, platform and licence
  badges, the site's poster), an "Office quality, measured" section with the card and a table of
  the scores, and the feature list as a table. Run-from-source folds into a `<details>` block.
- `docs/scores/README.md`: what each score covers, and the per-task record of the 24-task OfficeVal
  run of 2026-12-02 (mean 0.627; 0.659 with 097 rerun after #1204), which no log held.
- `docs/scores/scores.toml` and `office-agent/scripts/score_card.py`: the card, a light and a dark
  SVG, drawn from the TOML; `tests/test_score_card.py` fails when the SVGs, a record path or a
  README badge disagree with it.
- No eval was run for this.

## Not verified
- How GitHub itself renders the page: checked with a local Markdown render in light and dark.

## Follow-ups
- Update the DocOps score when the 30-task sample, and later the full dev set, is graded.
- The held-out scores, once a version is frozen.
