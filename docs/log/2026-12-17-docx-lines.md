# Keep code lines and hard breaks in a Doc exported to Word (shipped)

The shared Markdown subset joins paragraph lines and strips indentation.
The Doc export lost physical code lines and explicit paragraph breaks.

## Shipped

The Word export carries multiline text through the existing marker convention.
Code becomes literal run text. Paragraphs keep inline formatting and soft wraps
still join with a space. Word stores explicit breaks in the same paragraph.
The PDF print path and the shared Markdown parser are unchanged.

## Not verified

Desktop Word layout and native print dialogs. CheckDocument still withholds
page estimates for these constructs pending layout verification.
