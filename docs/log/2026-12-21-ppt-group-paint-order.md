# Keep covered slide text behind its shape during editable conversion

A generated slide could first display correctly, then promote unrelated
group text above an opaque shape when a different object was edited and
the page converted from SVG. The generated editor now retains paint
order for plain authored shapes and translated groups. It also keeps a
single continuous custom drawing in its authored position relative to
the editable text. Plain text remains editable.

Tests build and save real presentations, reopen, undo, and redo while
checking both relative paint orders, disjoint content, and shape and
text geometry.

A text that lies over one drawing and under a later one can't become a
text box of its own, because the drawings around it become one object.
Its group now stays a drawing, and the conversion names it among the
parts it kept.

## Not verified

The saved slides in PowerPoint on Windows.
