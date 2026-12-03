# The README's score card and poster span the page, and the features sit in a grid (shipped)

Why: the score card was narrower than the table under it, and the feature list read as a wall of
text.

## Shipped
- `office-agent/scripts/score_card.py`: the card is 1000 wide and titled "Benchmark scorecard", so
  it no longer repeats the section heading; the README shows it, and the poster, at the page's
  full width.
- `README.md`: dates in the score table stay on one line, the run conditions sit in small print
  under it, the features are a two-column grid of short cards that point to
  `office-agent/README.md` for detail, and the repository, contributing and licence sections fold
  into one "For developers" section.

## Not verified
- GitHub's own rendering: checked with a local Markdown render in light and dark.
