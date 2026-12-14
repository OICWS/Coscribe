# Chat file cards are one card for every kind, and a file's name in its panel has no extension and its menu starts under it (shipped)

Why: Collins found four problems in the file cards that #1331 unified: a Markdown file that is no Doc
said "Document" and kept the old three-dot button; the hover colour left a strip at the card's right
edge; the menu under a file's name in its panel hung left of the name; and an opened file's title
showed its extension (".docx", ".md").

## Shipped
- `chatlog/FileCards.tsx`: every card is one button, hovered edge to edge, with no three-dot menu
  of its own (a file's actions are under its name in its panel, or in the notice above the message
  box). A Markdown file that is no Doc says "Markdown".
- `artifacts/PanelFileMenu.tsx`: the menu under a file's name, in every panel (Slides, Word, Excel,
  Doc, designs) and the attachment view, starts at the name's left edge and is as wide as the name,
  at least 224 px so "Open in the default app" fits. `ArtifactMenu` takes the width and edge from it.
- A panel's title is the file's name without its extension (`fileTitle` in `lib/fileMentions.ts`):
  Word and Excel (`ViewerPanel.tsx`), Doc, design pages, and a deck before its own title loads (a
  deck's title was already its name without `.pptx`).

## Not verified
- On Windows; checked in Chromium with the stub model (screenshots in the PR).
