# Chat file cards are one card for every kind, and a file's name menu starts under the name (shipped)

Why: Collins found four problems in the file cards that #1331 unified: a Markdown file that is no Doc
said "Document" and kept the old three-dot button; the hover colour left a strip at the card's right
edge; the menu under a file's name in its panel hung left of the name; and the Doc menu's export
entries carried ".docx", "Print" and ".md" beside their labels.

## Shipped
- `chatlog/FileCards.tsx`: every card is one button, hovered edge to edge, with no three-dot menu
  of its own (a file's actions are under its name in its panel, or in the notice above the message
  box). A Markdown file that is no Doc says "Markdown".
- `artifacts/PanelFileMenu.tsx`: the menu under a file's name, in every panel (Slides, Word, Excel,
  Doc, designs) and the attachment view, starts at the name's left edge and is as wide as the name,
  at least 224 px so "Open in the default app" fits. `ArtifactMenu` takes the width and edge from it.
- `doc/DocPanel.tsx`: the export entries have no hint beside their labels.

## Not verified
- On Windows; checked in Chromium with the stub model (screenshots in the PR).
