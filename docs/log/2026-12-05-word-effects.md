# Word: effects, wrapping, equation accents and SmartArt node size

## What shipped
- The Word skill says how Word stores what WordEval's remaining dev failures got wrong: the
  order of a shape's or picture's effects and the scene a bevel needs, text effects as `w14:`
  run properties, text wrapping (through is not tight),
  an equation accent as `m:acc` rather than an accented letter, and a SmartArt node's Larger and
  Smaller as `custScaleX`/`custScaleY`. Word's nine reflection presets are listed with the values
  Word itself wrote when it applied each one to text, a shape and a picture on the maintainer's
  machine (Word writes `stA="600000"` for text preset 8; the skill gives `60000`).
- `ReadDocument` names what its markdown cannot show (equations with their text, SmartArt,
  charts, drawn shapes, floating pictures) and points a picture, shape, equation or SmartArt edit
  to the skill: an equation-only document read back as nothing.
- The coordinator's instructions send an edit of a .docx beyond its text to the Word skill, as
  they already do for .pptx.

## Checked
Graded in Word on the maintainer's machine: bevel, equation accent, wrap through, picture
reflection and SmartArt node pass; text reflection fails (Flash wrote a picture's values without
loading the skill), and an artistic effect cannot be made without Word: its layer must be an HD
Photo (`.wdp`), and Word drops any other, so the skill now says so.

Flash (effort low) on the seven failing dev cases, before grading: the bevel, artistic effect,
wrap-through, picture reflection, equation accent and SmartArt node now carry what Word writes.
Without the skill loaded Flash still wrote `y=ä` and a text reflection with a shape's values;
the `ReadDocument` note got the skill loaded on the equation and SmartArt cases.

## Not verified
- The grade in Word of these predictions.
- A text reflection: Flash did not load the skill for a plain-text document.
