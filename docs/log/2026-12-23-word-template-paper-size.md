# Keep landscape sections when changing a Word template's paper size

Why: Choosing another paper size without choosing an orientation left a landscape
section marked as landscape but gave it portrait dimensions. It printed vertically.

## Shipped
- A size-only change now uses each section's existing orientation. Explicit portrait
  or landscape overrides still apply to every section.

## Not verified
- Printing from Word on Windows.
