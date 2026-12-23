# Preserve word boundaries when listing SmartArt text

ListShapes read adjacent lines within a SmartArt node as one string, so the
numbers 12 and 34 separated by a soft line break were reported as 1234.

## Shipped
- Read an explicit DrawingML line break as a space, as for separate paragraphs.
  Adjacent runs that differ only in formatting still concatenate.

## Not verified
- Native Windows PowerPoint was not tested.

## Follow-ups
- None.
