# Reuse an unchanged generated slide picture (shipped)

Why: refreshing the Slides panel previously requested every slide image again, even after changing only one object (#1341 Batch 48 C2).

## Shipped
- A generated slide's picture has an identity for its own source, native picture inputs and authorized linked-image bytes, separate from its whole-deck editing version. The panel retains only a successfully drawn unchanged picture; a changed or unproved picture uses a new request. A stale requested picture identity is refused. Existing edit version, scope checks and no-store response policy remain.
- In a three-slide synthetic production-browser test, deleting one object drew only its own slide (1 request), reading without changes drew none, and changing another slide's external image drew only that slide (1 request); the other two thumbnails stayed unchanged. Actual save reopened successfully.

## Not verified
- Native Windows PowerPoint visual appearance and imported-deck fine-grained image reuse. Unproved/missing inputs conservatively refresh. This is not a persistent cache.

## Follow-ups
- None within C2; keep the existing normal merge checks and independent review.
