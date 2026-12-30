# Templates without the usual layouts (shipped)

Why: `WritePresentation` took its layouts by their place in the template, so a template with its
own layouts stopped it with a Python error (bug 391 of #1898).

## Shipped
- A slide uses the template's layout of the kind that it needs (title and content, title only, two
  contents, blank), as the layout itself says. Where none says so, it uses the one with a title
  that has the most room for the text; opening slides, vertical text and caption lines don't count.
- Placeholders of the layout that the slide does not fill are taken off, so no empty prompt stays.
- A table, icons and number cards stay below the title: a layout with its title at the top is
  preferred, else they start under it, and a title in the lower half is refused.
- A template with fewer than six layouts works. One that has no fitting layout is refused before
  anything is written, and the message names the slide, what it needs and the template's layouts.

## Not verified
- Real PowerPoint: the decks were laid out with LibreOffice.
