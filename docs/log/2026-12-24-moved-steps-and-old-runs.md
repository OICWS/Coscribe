# Tasks tell what moved, rename together and show old runs as they ran (shipped)

Why: four of the bugs in row T8 of Batch 46.

## Shipped
- Comparing two versions of a task names a step that runs at another point or on another path as
  "Moved". It said "The steps are the same" (bug 195). Only the fewest steps that explain the new
  order are named. When the paths of a choice or parallel step were added, removed or relabelled,
  the block is told as changed, and steps between those paths are not told as moved.
- Renaming several inputs or remembered values in one save renames all of them at once, so names
  can be swapped or handed on. One read could end up on another value (bug 332).
- A run's page, its report and its progress show the version the run ran, not the task as it is
  now (bug 340). While that version loads the page shows no steps. A fix offered in the report is
  still made for the task as it is now.
- Editing an element in a design page keeps the case of its CSS custom properties: `--Brand` and
  `--brand` are two (bug 218).

## Not verified
- The Windows desktop app.

## Follow-ups
- A task keeps its last 50 versions. A run of an older one is still shown with today's steps.
