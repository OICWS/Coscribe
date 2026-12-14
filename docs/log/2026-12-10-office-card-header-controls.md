# Excel and Word previews work like the Slides panel (shipped)

Why: The Excel and Word viewers opened from a conversation were missing the header controls shown by the Slides and Files panels. See #1301.

## Shipped

- Excel and Word headers show the file name on the left and reuse the dock's expand and close controls on the right.
- The file name is a button that opens the same menu as a deck's (Open in Excel or Word, Show in folder, and the artifact actions for a file coscribe made); the separate "Open in Excel" link and the Word preview's "Open in Word" button are gone (Collins, 2026-12-11, on #1331).
- The Word preview's page count and zoom sit centered at the bottom of the page; the zoom is the app's own menu, opening upwards, in place of the browser's select.
- A chat file card for a Word or Excel file no longer has its own three-dot menu: the actions are under the name in the panel.
- Vitest checks the button names against Slides, the name menu's entries and the cards; the Word e2e spec opens the original from the name menu.

## Not verified

- Windows desktop app.
- In a plain browser (not the desktop app), the removed "Open in Excel" link fell back to a download when the app could not open the file; the name menu's "Open in Excel", like a deck's, does not.

## Follow-ups

- A sent deck, Doc or design still has the card's three-dot menu as well as the one under its name in the panel; whether to drop it there too is open.
