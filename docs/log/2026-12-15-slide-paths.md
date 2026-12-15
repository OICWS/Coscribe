# Slide editing timings on main

## Method

Run `python -m scripts.measure_slide_paths` from `office-agent` with the project's
test dependencies on Linux. For one case append `fresh`, `template`, `style`, `save` or
`undo`. This run used main `09a2f86f`, CPython 3.11, Linux 6.18.64 x86-64 on an AMD
EPYC 9V74 with a two-CPU quota, 8 GiB limit and TMPDIR on tmpfs.

Each row is one observation in a new interpreter. The fixed fake model replays
two messages, a batch of file writes and one build request. We dispatch these
directly to the file toolkit and build tool. The fresh deck has 30 SVG pages,
each with a title and accent. The template case replaces the title on page 15 of
a deck built on example slide 2 of the test template. The style change recolours
the title and accent on all 30 pages. The panel cases use the editor source and
version for page 15 and the real history operation. No external Office conversion
or live inference ran.

Timers start after fixture setup, imports and any prior save. Save ends at the
return of the build, panel save or undo. First preview uses the same start and
ends when the server has produced SVG for page 1 (fresh) or 15 (edits).
Build counts cover the measured operation through preview. The script checks
that each build reached compilation, the rendered change is visible and the
PPTX reopens with 30 slides. Peak RSS includes setup and imports in that process.

| Path | Model turns / tool calls | Builds | First preview (ms) | Save (ms) | Peak RSS (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh SVG | 2 / 31 | 1 | 239.5 | 230.2 | 117.4 |
| Template edit | 2 / 2 | 1 | 169.6 | 155.7 | 128.8 |
| Style only | 2 / 31 | 1 | 131.6 | 122.8 | 118.2 |
| Single slide save | 0 / 0 | 1 | 140.1 | 129.3 | 126.0 |
| Undo | 0 / 0 | 1 | 150.7 | 143.8 | 131.7 |

## Follow-ups

The three longest times to first preview were fresh generation, template edit
and undo. #1359 tracks these observations. No optimisation was attempted.

## Not verified

Model latency, orchestration, HTTP, browser paint, native PowerPoint imports,
large media and machine-to-machine variation. A single run cannot establish
a stable ranking for close results or a regression threshold.
