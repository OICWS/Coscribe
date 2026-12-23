# Preserve one missing picture during a generated title edit (partly shipped)

## Shipped

A build now records the picture fingerprints consumed by each slide alongside the
source and slide digests. A simple generated title can save while another slide's
only PNG is absent if the original package, slide relationships and exact embedded
PNG prove the input. The preview can use those bytes. History and a reproducible
rebuild use a private compiler directory. The missing user file stays absent.

## Not verified

Windows PowerPoint rendering and broader image formats.

## Follow-ups

#1786 keeps missing target assets, replacements and older builds without per-slide
proof outside this recovery path. Review the proof before expanding edit scope.
