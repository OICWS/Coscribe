# Keep covered slide text behind its shape during editable conversion

A generated slide could first display correctly, then promote unrelated
group text above an opaque shape when a different object was edited and
the page converted from SVG. The generated editor now retains paint
order for plain authored shapes and translated groups. It also keeps a
single continuous custom drawing in its authored position relative to
the editable text. Plain text remains editable.

Tests build and save real presentations, reopen, undo, and redo while
checking both relative paint orders, disjoint content, and shape and
text geometry. The case with text between separate complex drawings
is still outside this correction; keep Bug 53 open for that case.
