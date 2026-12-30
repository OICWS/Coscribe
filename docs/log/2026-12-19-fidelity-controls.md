# Check the Office edit scorer against known answers (shipped)

The scorer penalised a correct date for a pre-existing formula error and accepted
a moved title as a text edit. [Reproduce the offline checks](../../office-agent/evals/README.md#check-the-scorer-offline)
with the pinned development files for #1510.

## Shipped

The controls construct each answer from its own copy of the original without
consulting the comparison. The production scorer checked every delivery twice.
Both passes gave these verdicts. The original hashes, previous outputs and answer
hashes matched. No model or provider call was made.

| Dev task | Answer | Expected | Observed | Evidence |
|---|---|---|---|---|
| Word 07 | Replace the level-two heading text | Pass | Pass | 11/11 protected fields kept |
| Word 07 | Unchanged | Edit failure | Edit failure | Facts and headings |
| Word 07 | Write the new text in the next paragraph | Edit failure | Edit failure | Facts and headings |
| Word 07 | Correct heading and delete the empty paragraph | Preservation failure | Preservation failure | Paragraph 2, its ID and body structure |
| Excel 20 | Write the date as a number with format `yyyy-mm-dd` in C3 | Pass | Pass | 54/54 protected fields kept |
| Excel 20 | Unchanged | Edit failure | Edit failure | Cell and number format |
| Excel 20 | Write the date in C4 | Edit failure | Edit failure | Cell and number format |
| Excel 20 | Correct date and alter the neighbouring date-time | Preservation failure | Preservation failure | Cell `Data Types!C4` |
| PowerPoint 22 | Replace the first displayed title in place | Pass | Pass | 68/68 protected fields kept |
| PowerPoint 22 | Unchanged | Edit failure | Edit failure | Facts |
| PowerPoint 22 | Change slide 2 | Edit failure | Edit failure | Facts |
| PowerPoint 22 | Correct title and override the inherited position | Preservation failure | Preservation failure | Left and top of shape 2 on slide 1 |

Excel's original `Data Types!C22` contains `=1/0` without a saved result. The scorer
recalculates an input copy to establish the error before using the engine's edit
comparison. PowerPoint now grants a literal replacement access to the text field,
keeping the other shape fields in the comparison. Word 07 keeps the original
heading level. The separate heading-style regression belongs to #1692.

## Not verified

Visual fidelity and behaviour in native Microsoft Office. These controls do not
measure agent performance.

## Follow-ups

Quality independently checks the same twelve outcomes under #1510.
