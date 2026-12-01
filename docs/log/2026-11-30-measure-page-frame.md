# measure_picture finds the background inside a frame drawn round the page (shipped)

Why: measure_picture took the background from the area that encloses the most, holes filled. A
picture with a thin frame round the page (053's blue border) made that the frame, so it reported
the background as the frame's blue and every border was measured against the wrong colour, and
the frame itself was dropped as a ring.

## Shipped
- `tools/office/pptx/picture_measure.py`: the background is the area with the most pixels of
  its own. A rectangular ring round it in another colour is listed as a box with `fill none`
  and its border's colour and width, measured across the top side on the picture.

## Checked
- `tests/tools/office/pptx/test_picture_measure.py`: a white page with a 4-pixel blue frame
  reads as background white and a frame box with fill none and a 3.2 border (4 px at 0.8).
- The listings for the other picture-to-slide dev pictures (046, 051, 052, 055, 056, 057) are
  unchanged; 053's background is now white and its frame `36 1 1208 718 fill none border
  #275FAC 3.0`.
- Live, DeepSeek Flash, 053: 0.42 and 0.30 (0.40 and 0.21 in the last two runs before). One
  run drew the frame as an unfilled blue box; within run-to-run noise on the total.
