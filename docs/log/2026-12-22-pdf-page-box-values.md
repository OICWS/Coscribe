# Compare PDF page boxes by coordinate value

A title-only edit was reported as collateral page geometry when an editor wrote equivalent page
coordinates as real numbers rather than integers. Compare the four numeric coordinates of a
valid MediaBox, CropBox, ArtBox, BleedBox or TrimBox by exact numeric ratio, not by serialization.
Missing boxes, rotation, units, malformed box objects and other PDF objects keep their old checks.

Author check: qpdf-backed files with 400 and 400.0 had pixel-identical Poppler renders; the
read-only edit check now reports just the title. A real 0.25-point change is still flagged and
changes that render. A 0.00000001-point change is also flagged without rounding. The five box
types and the missing-versus-explicit control were exercised. No native desktop save was tested.
