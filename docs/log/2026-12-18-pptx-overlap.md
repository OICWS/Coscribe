# Distinguish slide text from its frame

CheckDocument and the saved-deck checker use conservative single-line bounds to rule
out collisions in intersecting frames. Remaining candidates get a warning because a
saved frame alone cannot prove that the rendered letters collide. The compiler keeps
its measured-line errors. The contrast checks are unchanged.

Verified controls 6–8 of layout-controls.pptx against LibreOffice PDF text spans.
PowerPoint desktop rendering was not tested.
