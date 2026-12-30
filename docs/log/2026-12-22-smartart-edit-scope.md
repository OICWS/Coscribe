# Refuse single-shape edits to shared SmartArt data (shipped)

Why: A copied slide can point to the original diagram. Editing one diagram could change both and return a clean receipt.

## Shipped
- A diagram data edit now requires a single reference from one slide. Shared data remains readable; an edit refuses before saving. Independently owned diagrams keep their existing editing path.

## Not verified
- Native Windows PowerPoint rendering was not exercised.

## Follow-ups
- Copy-on-write for shared SmartArt would let both diagrams remain independently editable.
