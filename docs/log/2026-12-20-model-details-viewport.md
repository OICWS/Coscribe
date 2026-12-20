# Model details stay inside the window (shipped)

Why: A capability-rich model's hover card could extend below the composer
viewport, hiding its bottom rows.

## Shipped
- The composer and settings share a capability card that clamps to the
  available viewport when the card fits, including when its contents wrap.
- The model picker browser regression checks that the entire capability card
  is visible and that choosing a model still closes it.

## Not verified
- Native Windows desktop rendering; windows too short to fit the whole card.

## Follow-ups
- None.
