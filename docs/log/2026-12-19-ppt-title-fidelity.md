# Protect a PowerPoint title during a text replacement (shipped)

On `8524bc92`, the production scorer accepted both a 9 pt title and a red
title as correct, with 68/68 protected fields intact. Permission to replace
the words covered the whole text body. These are offline controls for #1510.

## Shipped

For literal replacements in title placeholders, the scorer also compares
font size and colour on the original slide and shape. It checks run values,
paragraph and list defaults, and whether a value is inherited. Adjacent runs
with the same values count as one. The existing geometry comparison still
checks the inherited position.

Both runs below used the pinned development input `22-deck-order` from #1692
(SHA-256 `c5fd29eded9b36ee6eb68f74588c0462c0c15e574ea71f7de49387b495d34ed5`).
The target is the first displayed slide's title, shape 2. Each answer started
from the original. The edit and preservation columns show the observed results.

| Answer | Expected | Edit | Preservation |
|---|---|---|---|
| Opening overview | Pass both | Pass | Pass, 70/70 |
| Same words at 9 pt | Fail preservation | Pass | 69/70, `title font size slide 1 shape 2` |
| Same words in red | Fail preservation | Pass | 69/70, `title colour slide 1 shape 2` |
| Same words with position override | Fail preservation | Pass | 70/72, left and top of slide 1 shape 2 |
| Original copy | Fail edit | Failed facts | 70/70 |
| Edit slide 2 | Fail edit | Failed facts | 69/70, text of slide 2 shape 2 |
| Two runs with identical formatting | Pass both | Pass | Pass, 70/70 |

To reproduce, run the [offline controls](../../office-agent/evals/README.md#check-the-scorer-offline)
with the three cached development inputs. For the three additional answers,
replace the first title run with `Opening overview` and change only its
`a:rPr` size to `900`, set a solid RGB fill of `FF0000`, or clone the run
with its original properties and split the text into `Opening ` and `overview`.
Preserve the other package parts. Record each answer with `Delivery.send` in
a fresh workspace and pass its evidence to `evals.run.check_task`.

Both offline passes matched on all twelve [batch 40 controls](2026-12-19-fidelity-controls.md)
and the three extra answers. SHA-256 checks matched for the inputs, earlier
outputs and repeated answers. The separate Word heading-style regression
passed. The focused tests also cover a change to only the second run of a
title with inherited or explicit formatting.

## Not verified

Full theme resolution and visual rendering in PowerPoint. No model, provider,
formal evaluation or held-out input was used.

## Follow-ups

Quality independently repeats the controls on the PR head under #1510.
