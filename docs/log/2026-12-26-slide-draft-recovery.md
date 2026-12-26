# Apply an unchanged slide’s draft after another slide changes (shipped)

A change to slide 1 could leave a private draft of slide 2 available only for download or discard (#1382).

## Shipped

- The Slides panel records an optional fingerprint in the existing private draft. It includes the target page and package dependencies. For generated pages it also includes the authored page identity and picture inputs.
- Apply uses the full revision observed at recovery. The normal save still checks it. A changed target, reordered page, missing proof after a version change or conflicting save leaves the draft available. Older drafts retain their original exact-version behavior.

## Not verified

- Windows PowerPoint rendering. The checks used synthetic native and generated presentations.

## Follow-ups

- None for this change.
