# Keep PowerPoint build-ins on the generated page (shipped)

AddAnimation previously changed the PowerPoint file alone (#2083).

## Shipped

- Store the animation, trigger, duration, delay and paragraph setting in
  the page. Rebuild the native timing tree from that sequence.
- Refuse a missing or renamed target. Retaining just a shape number could
  animate a different object after a later edit.
- Compare the compiled timing with the native edit before publishing.
  Reopening a generated deck still allows a word edit and undo.
- On the first panel edit of an anonymous shape, bind its new name only
  to the original name and number together. Prove the timing again on
  the complete slide before publishing.

## Not verified

- PowerPoint playback on Windows, including triggers and paragraph timing.
