# Chat chart axes (#1609, bug 6)

ChatPlot now measures formatted SVG ticks to reserve the left margin. For ISO dates, it fits full labels at a readable interval including both endpoints. Point selection and the table still use every row.

The trend-input.xlsx Playwright regression failed on 69094bbd with clipped millions and repeated 2026… labels. It passed after the change at 1600, 1120, 760 and back to 1600 px, including tooltip, table and source bytes. Negative values, percentages and ordinary categories passed in Chromium. Other browser engines and native desktop rendering were not checked.
