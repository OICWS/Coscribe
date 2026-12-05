# The Word skill says how Word stores a crop, a rotation, SmartArt and a header or footer (shipped)

Why: the first WordEval sample (35 dev cases, Flash at effort low, graded in Word on Windows) passed
19. Four of the failures were the agent editing the XML by script in a way Word does not read as the
edit: it cut a picture's pixels instead of cropping it, swapped a shape's width and height instead of
rotating it, wrote a footer in the `Normal` style with its references after `<w:pgSz>`, and wrote
SmartArt parts Word refused to open (a `dataModel` nested in a `dataModel`).

## Shipped
- `builtin_skills/word/SKILL.md`: a section on these four edits (`srcRect` and the new extent,
  `rot` with the size kept, the `Header`/`Footer` style, `w:ptab` and the order in `<w:sectPr>`, the
  four SmartArt parts), and the skill's description names them so the agent loads it first.
- Rerun of the six cases in the cloud: both crops now use `srcRect` (3.125% and 12.5% a side, the
  sizes WordEval expects), the rotation is `rot="5400000"` with the size kept, and the footers and
  headers use the `Footer`/`Header` styles. Not yet graded in Word.

## Not verified
- The Word grade of the rerun: it needs the Windows machine (`python -m evals.external_wordeval
  collect`, then WordEval's own evaluator).
- Whether Word opens the SmartArt the agent now writes.

## Follow-ups
- WordEval failures left as they are: reflection, bevel, artistic effects, wrap type, cover page,
  equation accents, gallery headers and footers (content controls bound to document properties).
