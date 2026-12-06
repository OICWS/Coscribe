# Office cards in chat (partly shipped)

A chat reply can put a card next to the words that introduce it. See
[#1235](https://github.com/OICWS/Coscribe/issues/1235).

## Shipped

- `ShowInteractiveVisual` describes key figures (metrics with their change), a comparison of
  options, the findings of a check, a chart from given numbers, steps, a checklist, a timeline,
  a board and a diagram. The tool checks each kind's data and returns what is wrong to the
  model, so a bad visual never reaches the person as an empty card.
- A chart drawn from numbers the model gives always says where they came from: a named
  source, illustrative data, or the assistant.
- A visual the client cannot draw (an older or unknown kind) shows its content as text, and
  the simple view keeps the lead-in before each visual and the explanation between them.

## Not verified

- Windows desktop and a provider matrix for visual selection.

## Follow-ups

- A finding that opens its file at the cell or paragraph it names; today it opens the file.
- Keeping a person's control state (a ticked checklist) across reloads.
