# The change list of a deck answers what was checked by script (shipped)

Why: with the list of changes in the result, the model still wrote scripts after an edit. They
asked the same few things every time, and the list answered them only in the file's own marks.
Row W3 of batch 48 in #1341.

## Shipped
- For PowerPoint each changed paragraph has the format its reader sees (size, font, bold, colour,
  bullet, level, spacing), whatever part of it comes from the layout, the master or the theme; what
  it was before where that differs; and for a new paragraph, whether it looks like the one beside it.
- It says how many lines the paragraph takes now and took before, and whether its box still holds
  the text. The advice beside it is to tell the user, not to make the text smaller.
- A table cell with another fill is named by row and column. Texts of added and removed objects are
  listed. The parts that a deck's first notes bring are one line.
- `everything_else` says so when all the rest is the same. A file that began as a copy is compared
  with the file it was copied from through every later edit, and `source_file` says that one is
  unchanged.
- The closing check of a deck no longer names a smaller size as a way out when text runs over.
- The PowerPoint editing skill names the list as the check after an edit.
- `coscribe_pptx.shown_text` reads a text's shown format; the Slides panel's own reader of the
  same rules now uses it.

## Verified
- About 1,000 broken decks: each change the engine's check reports is in the list.
- Six recorded requests were run again with the real model.

## Not verified
- Lines are worked out without PowerPoint, so they are given as "about". A table's own style is not
  read: a header row that is bold only through it reads as not bold.
- Word and Excel: they keep the list as it was.
