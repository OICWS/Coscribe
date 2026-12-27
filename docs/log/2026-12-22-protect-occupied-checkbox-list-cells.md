# Protect existing cells when generating a checkbox list (shipped)

A note or a user formula mentioning a checkbox count range could be mistaken
for generated list output and overwritten.

## Shipped
- Check that each occupied output cell is already the exact generated formula
  for its address before changing the list. An empty destination or an unchanged
  generated list can still be used. Unrelated notes and formulas cause a refusal.

## Not verified
- Native Windows Excel; this is a pre-save validation change.

## Follow-ups
- None.
