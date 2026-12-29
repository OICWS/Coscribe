# Keep PowerPoint editing controls visible while scrolling

## Shipped

At 100% zoom, a long PowerPoint title could remain visible after its
formatting bar had scrolled off the left edge. The bar now follows the
selected shape inside the visible part of the slide. On a narrow stage,
it measures the wrapped controls before choosing a position.

The regression scrolls the same title in both directions and clicks
Edit text. In the failing case the controls were 324 pixels outside the
stage. The same check now passes with the test preview and LibreOffice.

## Follow-ups

#2083 tracks the formatting commands and edits to changed slides.

## Not verified

Windows: check the controls at fractional display scaling in #2024.
