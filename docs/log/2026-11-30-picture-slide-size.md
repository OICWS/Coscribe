# A picture redrawn as a slide gets the picture's own size (shipped)

Why: the pptx-pages skill had the agent measure a picture onto a 1280x720 page, fitted in
proportion and centred. A picture that is not 16:9 then sat shifted and squeezed: in OfficeVal
051 (a 1382x720 flow chart) every box came out a few percent lower than in the picture, and a
checker that places each box by its fraction of the page missed nearly all of them (0.10).

## Shipped
- The skill's "Redrawing a picture as an editable slide" step 1: unless the user asks for 16:9
  or the slide joins an existing deck, the page's viewBox is the picture's own pixel size (at
  most 1920 on its longer side), and measure_picture is given that width and height, so every
  element keeps its place with nothing stretched. The 16:9 mapping stays for when it is asked.

## Checked
- Live, DeepSeek Flash, two runs each: 051 0.35 and 0.34 (before 0.10; both slides 14.4x7.5 in,
  the picture's size); 057, which already asked for the picture's size, 0.22 and 0.20 (before
  0.18).
