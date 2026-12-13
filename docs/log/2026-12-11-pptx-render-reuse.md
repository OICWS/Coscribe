# Reuse PowerPoint layout and picture measurements (#1359)

WritePresentation, FillTemplate and EditSlideText use one Office layout for both the
thumbnail and the overflow check. The PDF lives only for those checks. A failed conversion
or damaged PDF reports skipped checks while preserving the saved deck. The pages skill
groups compatible template edits and distinguishes a style reference from a faithful redraw.

MeasurePicture and the build share up to eight reports and their text positions, keyed by
image content and page dimensions. Files over 2 MiB bypass the cache. Template shape ID
assignment uses a set of copied nodes, preserving their original order for renumbering.

## Local measurements

Median milliseconds on Linux with Python 3.11 against 4ba2f646. Five samples each,
except three for read and save. These isolate local operations and exclude model latency.

| Operation | Before | After |
| --- | ---: | ---: |
| Check text positions after measuring the flowchart fixture on a 1280 × 720 page | 164.292 | 0.017 |
| Renumber 1,200 copied rectangles on one slide | 24.747 | 3.277 |
| Read first slide SVG in a 30-page deck | 5.892 | 7.029 |
| Read parts and save a one-word change on that slide | 108.298 | 123.480 |

The last two rows exercise unchanged code on 30 copies of the template test's SVG page
without a template. They were slower in this sample. No whole-deck speedup is established.

## Not verified

Windows PowerPoint timing and repair prompts, live model tool counts and total task latency
remain open. The conversion count test uses a stand-in that writes a real PDF.
