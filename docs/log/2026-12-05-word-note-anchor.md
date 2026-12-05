# The Word skill says where a footnote and an endnote go (shipped)

Why: the Word regrade of `docs/log/2026-12-05-word-script-edits.md` passed the crops and the
rotation, but WordEval's compositional case 5292ad1d5c2c ("a footnote after the word 'TARGET' ...
and an endnote ...") failed because the agent put the endnote at the end of the paragraph.

## Shipped
- `builtin_skills/word/SKILL.md`: a bullet on footnotes and endnotes (the reference run and its
  style, the note in `footnotes.xml`/`endnotes.xml` after the separators, and a place named once
  applying to every note the sentence asks for); the description names them.
- Rerun of the case in the cloud (Flash, effort low): both marks now follow "TARGET", the footnote's
  first. Not yet graded in Word.

Word regrade of the earlier six cases: both crops and the rotation pass; Word opens the SmartArt
(graded an error because WordEval's check does not accept Chinese Word's layout name); the
three-column footer lacks its "[Type here]" placeholders.

## Not verified
- The Word grade of this rerun.

## Follow-ups
- Gallery headers and footers (ViewMaster, Ion) need Word's own building blocks; left as they are.
