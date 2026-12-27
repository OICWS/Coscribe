# PowerPoint text, colour and link edits keep what was not asked for (shipped)

**Why:** Ten reported defects had one cause. Each tool wrote a property its own way: it built
the paragraph, the colour, the link or the style again and lost what the old one also held. A new
number lost the bold red of the old one, a fill lost its transparency, a link its tooltip.

## Shipped
- `coscribe_pptx.text_edit` changes text word by word. Kept words keep their run with its font,
  colour and link. New words look like the words they replace. The title, the body, table cells,
  notes and find and replace all use it, so writing back the same text changes nothing.
- A change that crosses the edge of a link, or a page number, date or equation, is refused with
  what to do instead. An empty text clears the old one, links and fields included.
- `coscribe_pptx.appearance` changes one colour or link. A fill keeps its opacity, a two-colour
  gradient has exactly these two colours, a text colour reaches page numbers and dates, and a link
  keeps its tooltip. The Slides card's fill action uses it too.
- `CopyShapeFormat` copies one reference of the theme style, not the whole style, and no links.
- `EditShape` takes the position it reported as unchanged, and a placeholder that had its size
  from the layout keeps it when it moves.
- The save check knows links, lines, outlines, effects, text colours and text formats as fields of
  their own. A text edit that loses a link or a field is refused, where before the whole text body
  counted as asked for.

## Not verified
Desktop PowerPoint on Windows.

## Follow-ups
- Transitions, animations, connectors, backgrounds and icons (the other part of T1).
- `WritePresentation` and `FillTemplate` still fill a placeholder from scratch.
- `EditShape` counts `gradient_angle` counter-clockwise, while its description says clockwise.
