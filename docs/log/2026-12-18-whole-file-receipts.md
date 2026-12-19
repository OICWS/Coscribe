# Verified whole-file replacements in Word and PowerPoint

An existing report could be overwritten after another writer saved a newer version
during generation. The caller also had no record of what the replacement removed.

## Shipped

- `WriteDocument`, `WritePresentation` and `FillTemplate` bind the output and any
  template to their revisions before rendering. The existing single-file commit
  checks the staged package against the complete rendered bytes and checks the
  revisions again before publishing.
- A replacement receipt reports the previous Word package part count or PowerPoint
  slide count. New files keep their existing creation response.
- A conflicting save or a change to the staged package stops publication. The
  scheduled report path retains its previous undo copy if rendering fails.

## Not verified

- Manual inspection in desktop Word and PowerPoint.
