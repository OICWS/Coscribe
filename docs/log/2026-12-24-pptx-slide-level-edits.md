# PowerPoint edits that touch the whole slide keep the rest of it (shipped)

**Why:** Nine reported defects were about what lies around a shape: the slide's transition, its
animations, the lines glued to it, its background and the SVG behind an icon. A tool put its
element in the wrong place, left a reference to something gone, or changed only the half that
PowerPoint does not show.

## Shipped
- `SetTransition` keeps when the slide advances, its sound and the direction of an effect it
  already has. It reads and replaces the form PowerPoint writes itself, a choice between a new and
  an old version, and the save check compares the advance settings apart from the effect.
- A first animation, sound or video goes before the slide's extensions, and an automatic one waits
  for the main sequence, whatever number that has. Animations written as a choice between versions
  are refused.
- `DeleteShape` frees the connectors glued to the shape, removes its animations and says so. It
  refuses while the shape starts another one's animation or a recorded event names it. The Slides
  card's delete does the same (`coscribe_pptx.references`).
- `SetSlideBackground` replaces the picture it set before. It refuses while another picture or an
  opaque shape covers the slide, since nobody would see the new one.
- `RecolorIcon` recolours the SVG that PowerPoint shows and not only the bitmap beside it, as a
  part of its own. `ReplaceImage` takes the old SVG away.
- The Slides card can clear or add the notes of the first slide while a later one has notes.
- Its underline button is on only when all of the text is underlined.

## Not verified
Desktop PowerPoint on Windows, animations and transitions in a slide show included.

## Follow-ups
- An animation that follows a deleted one keeps its start time, so a gap can stay.
